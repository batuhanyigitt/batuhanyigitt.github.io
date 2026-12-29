<?php
/**
 * Plugin Name: CommerceFlow review notes
 * Version: 1.2.0
 * Description: Lets CommerceFlow hold a flagged order, write an operator's decision onto it as a private note, take
 *              back its own hold after an approval and cancel the order after a rejection. Nothing else. WooCommerce
 *              has no such narrow permission: its own API needs publish_shop_orders, which also allows creating orders
 *              and refunds. This endpoint needs only the commerceflow_write_review_notes capability, held by the
 *              "CommerceFlow note writer" role.
 *
 * POST /wp-json/commerceflow/v1/orders/<order_id>/review-notes   {"marker": "...", "note": "..."}
 *   201 {"note_id": 123, "created": true}    note added (private: the customer is not emailed)
 *   200 {"note_id": 123, "created": false}   a note with this marker already exists; nothing added
 *   With "release_order": true an approval ends the hold that belongs to this review.
 *   With "cancel_order": true a rejection cancels an order that is not sent yet. Once for each review: when the shop's
 *   staff open the order again, a late retry does not cancel it a second time.
 *
 * POST /wp-json/commerceflow/v1/orders/<order_id>/hold   {"review_id": 123}
 *   200 {"order_status": "on-hold"}   a paid order waits for the decision; any other order stays as it is
 *
 * The other way round: when a person in WooCommerce sends a held order on, or opens a rejected one again, the order
 * carries that decision ("commerceflow_shop_decision") and the order webhook brings it to CommerceFlow.
 *
 * Idempotent: CommerceFlow retries after timeouts, so a note is identified by its marker and never added twice.
 */

defined('ABSPATH') || exit;

const COMMERCEFLOW_NOTES_CAP = 'commerceflow_write_review_notes';
const COMMERCEFLOW_NOTES_ROLE = 'commerceflow_note_writer';
const COMMERCEFLOW_NOTE_MARKER = '/^\[CommerceFlow review #[1-9][0-9]{0,18}\]$/';
const COMMERCEFLOW_HOLD_META = 'commerceflow_hold_review_id';
const COMMERCEFLOW_HELD_FROM_META = 'commerceflow_held_from';
const COMMERCEFLOW_REJECTED_META = 'commerceflow_rejected_review_id';
const COMMERCEFLOW_SHOP_DECISION_META = 'commerceflow_shop_decision';
const COMMERCEFLOW_NOTE_MAX_BYTES = 6000; // CommerceFlow notes stay under 1,500 characters

add_action('init', function () {
    if (get_role(COMMERCEFLOW_NOTES_ROLE)) {
        return;
    }
    add_role(COMMERCEFLOW_NOTES_ROLE, 'CommerceFlow note writer', [
        'read' => true,
        COMMERCEFLOW_NOTES_CAP => true,
    ]);
});

add_action('rest_api_init', function () {
    register_rest_route('commerceflow/v1', '/orders/(?P<order_id>[0-9]+)/review-notes', [
        'methods' => 'POST',
        'callback' => 'commerceflow_add_review_note',
        'permission_callback' => function () {
            return current_user_can(COMMERCEFLOW_NOTES_CAP);
        },
        'args' => [
            'order_id' => ['type' => 'integer', 'required' => true, 'minimum' => 1],
            'marker' => ['type' => 'string', 'required' => true],
            'note' => ['type' => 'string', 'required' => true],
            'cancel_order' => ['type' => 'boolean', 'default' => false],
            'release_order' => ['type' => 'boolean', 'default' => false],
        ],
    ]);
    register_rest_route('commerceflow/v1', '/orders/(?P<order_id>[0-9]+)/hold', [
        'methods' => 'POST',
        'callback' => 'commerceflow_hold_order',
        'permission_callback' => function () {
            return current_user_can(COMMERCEFLOW_NOTES_CAP);
        },
        'args' => [
            'order_id' => ['type' => 'integer', 'required' => true, 'minimum' => 1],
            'review_id' => ['type' => 'integer', 'required' => true, 'minimum' => 1],
        ],
    ]);
});

add_action('woocommerce_order_status_changed', 'commerceflow_follow_shop', 10, 4);
add_action('add_meta_boxes_shop_order', 'commerceflow_add_order_review_box');
add_action('add_meta_boxes_woocommerce_page_wc-orders', 'commerceflow_add_order_review_box');
add_action('admin_enqueue_scripts', 'commerceflow_enqueue_order_review_styles');

function commerceflow_add_order_review_box(): void
{
    $screen = get_current_screen();
    add_meta_box('commerceflow-ai-review', __('CommerceFlow AI', 'commerceflow'),
        'commerceflow_render_order_review', $screen, 'normal', 'high');
}

function commerceflow_enqueue_order_review_styles(): void
{
    $screen = get_current_screen();
    if (!$screen || !in_array($screen->id, ['shop_order', 'woocommerce_page_wc-orders'], true)
        || ($_GET['action'] ?? '') !== 'edit'
    ) {
        return;
    }

    wp_register_style('commerceflow-order-review', false, [], '1.0.0');
    wp_enqueue_style('commerceflow-order-review');
    wp_add_inline_style('commerceflow-order-review', <<<'CSS'
#commerceflow-ai-review .inside { padding: 0; margin: 0; }
.commerceflow-review {
    padding: clamp(16px, 3vw, 26px);
    color: #242046;
    background: linear-gradient(120deg, #f1edff, #f7f8ff 60%, #eef7ff);
}
.commerceflow-review__header,
.commerceflow-review__footer { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.commerceflow-review__header { justify-content: space-between; }
.commerceflow-review__title { display: flex; align-items: center; gap: 10px; font-size: 15px; font-weight: 650; }
.commerceflow-review__mark {
    display: grid; place-items: center; width: 34px; height: 34px;
    border-radius: 9px; color: #fff; background: #4a2ca1; font-size: 12px; letter-spacing: .04em;
}
.commerceflow-review__reference { color: #50466d; font-size: 12px; font-weight: 600; }
.commerceflow-review__metrics {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr));
    gap: 10px; margin: 16px 0;
}
.commerceflow-review__metrics > div {
    min-width: 0; background: #fff; border: 1px solid #ded7f1;
    padding: 12px 14px; border-radius: 10px;
}
.commerceflow-review__metrics dt { color: #50466d; font-size: 12px; }
.commerceflow-review__metrics dd { margin: 5px 0 0; font-size: 15px; font-weight: 650; overflow-wrap: anywhere; }
.commerceflow-review__metrics [data-tone="high"],
.commerceflow-review__metrics [data-tone="rejected"] { color: #9c2843; }
.commerceflow-review__metrics [data-tone="medium"] { color: #865400; }
.commerceflow-review__metrics [data-tone="low"],
.commerceflow-review__metrics [data-tone="approved"] { color: #176247; }
.commerceflow-review__footer { justify-content: space-between; color: #50466d; }
.commerceflow-review .commerceflow-review__link { color: #fff; background: #4a2ca1; border-color: #4a2ca1; }
.commerceflow-review .commerceflow-review__link:hover { color: #fff; background: #352075; border-color: #352075; }
.commerceflow-review .commerceflow-review__link:focus-visible { outline: 2px solid #171038; outline-offset: 3px; }
CSS);
}

/**
 * Show the last CommerceFlow decision delivered to this order.
 *
 * @param WC_Order|WP_Post $order WooCommerce order or the legacy order post.
 */
function commerceflow_render_order_review($order)
{
    if ($order instanceof WP_Post) {
        $order = wc_get_order($order->ID);
    }
    if (!$order instanceof WC_Order || !current_user_can('edit_shop_order', $order->get_id())) {
        return;
    }

    $notes = wc_get_order_notes([
        'order_id' => $order->get_id(),
        'type' => 'internal',
        'limit' => 25,
        'orderby' => 'id',
        'order' => 'DESC',
    ]);
    $summary = null;
    foreach ($notes as $note) {
        $summary = commerceflow_parse_review_note((string) $note->content);
        if ($summary !== null) {
            break;
        }
    }

    echo '<section class="commerceflow-review" aria-label="' . esc_attr__('CommerceFlow AI', 'commerceflow') . '">';
    echo '<div class="commerceflow-review__header"><div class="commerceflow-review__title">';
    echo '<span class="commerceflow-review__mark" aria-hidden="true">AI</span>';
    echo esc_html__('AI risk review', 'commerceflow') . '</div>';
    if ($summary !== null) {
        echo '<span class="commerceflow-review__reference">'
            . esc_html(sprintf(__('Review #%s', 'commerceflow'), $summary['id'])) . '</span>';
    }
    echo '</div>';
    if ($summary === null) {
        echo '<p>' . esc_html__('No CommerceFlow review found in the latest 25 private notes.', 'commerceflow') . '</p>';
        echo '</section>';
        return;
    }

    $decisions = ['Approved' => __('Approved', 'commerceflow'), 'Rejected' => __('Rejected', 'commerceflow')];
    $actions = [
        'approve' => __('Approve', 'commerceflow'),
        'request_info' => __('Request more information', 'commerceflow'),
        'hold' => __('Hold', 'commerceflow'),
        'escalate' => __('Escalate', 'commerceflow'),
    ];
    $risks = ['low' => __('Low', 'commerceflow'), 'medium' => __('Medium', 'commerceflow'), 'high' => __('High', 'commerceflow')];
    $unavailable = __('Unavailable', 'commerceflow');
    $metrics = [
        [__('AI recommendation', 'commerceflow'), $actions[$summary['action']] ?? $unavailable, ''],
        [__('AI risk level', 'commerceflow'), $risks[$summary['risk']] ?? $unavailable, $summary['risk']],
        [__('Operator decision', 'commerceflow'), $decisions[$summary['decision']], strtolower($summary['decision'])],
        [__('WooCommerce status', 'commerceflow'), wc_get_order_status_name($order->get_status()), ''],
    ];
    echo '<dl class="commerceflow-review__metrics">';
    foreach ($metrics as [$label, $value, $tone]) {
        echo '<div><dt>' . esc_html($label) . '</dt><dd data-tone="' . esc_attr($tone) . '">'
            . esc_html($value) . '</dd></div>';
    }
    echo '</dl>';

    $dashboard = defined('COMMERCEFLOW_DASHBOARD_URL') ? COMMERCEFLOW_DASHBOARD_URL : '';
    if ($dashboard === '' && wp_get_environment_type() === 'local') {
        $dashboard = 'http://127.0.0.1:3000';
    }
    $url = $dashboard ? esc_url(rtrim($dashboard, '/') . '/reviews/' . $summary['id'], ['http', 'https']) : '';
    echo '<div class="commerceflow-review__footer"><span>'
        . esc_html(sprintf(__('Synced to WooCommerce %s', 'commerceflow'), wc_format_datetime($note->date_created)))
        . '</span>';
    if ($url !== '') {
        echo '<a class="button commerceflow-review__link" href="' . $url . '">'
            . esc_html__('Open review in CommerceFlow', 'commerceflow') . '</a>';
    }
    echo '</div></section>';
}

/**
 * Read the structured header before free-form operator text.
 *
 * @return array{id: string, decision: string, action: string, risk: string}|null
 */
function commerceflow_parse_review_note(string $note): ?array
{
    $pattern = '/\A\[CommerceFlow review #([1-9][0-9]{0,18})\] (Approved|Rejected) by [^\r\n]* on '
        . '[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2} UTC\.\R'
        . '(?:AI suggestion: (approve|request_info|hold|escalate)\.\R)?'
        . '(?:AI risk level: (low|medium|high)\.\R)?Reason:/';
    if (!preg_match($pattern, $note, $parts)) {
        return null;
    }
    return ['id' => $parts[1], 'decision' => $parts[2], 'action' => $parts[3] ?? '', 'risk' => $parts[4] ?? ''];
}

/** Changes the status without an e-mail to the customer: the shop decides what to tell them. */
function commerceflow_set_status_quietly(WC_Order $order, string $status, string $note): bool
{
    $emails = [
        'customer_on_hold_order', 'customer_processing_order', 'new_order', 'cancelled_order', 'customer_cancelled_order',
    ];
    foreach ($emails as $email) {
        add_filter('woocommerce_email_enabled_' . $email, '__return_false', PHP_INT_MAX);
    }
    remove_action('woocommerce_order_status_changed', 'commerceflow_follow_shop', 10);
    try {
        return (bool) $order->update_status($status, $note, false);
    } finally {
        foreach ($emails as $email) {
            remove_filter('woocommerce_email_enabled_' . $email, '__return_false', PHP_INT_MAX);
        }
        add_action('woocommerce_order_status_changed', 'commerceflow_follow_shop', 10, 4);
    }
}

/**
 * Somebody or something else than CommerceFlow changed the status of an order that has a review.
 *
 * A person who sends a held order on, or opens a rejected order again, has decided: the order carries this decision.
 * A payment message that arrives late is no decision: the order goes back on hold.
 */
function commerceflow_follow_shop($order_id, string $from, string $to, WC_Order $order): void
{
    $held = (string) $order->get_meta(COMMERCEFLOW_HOLD_META);
    $rejected = (string) $order->get_meta(COMMERCEFLOW_REJECTED_META);
    if ($from === 'cancelled' && $rejected !== '') {
        $review = $rejected;
    } elseif ($from === 'on-hold' && (string) $order->get_meta(COMMERCEFLOW_HELD_FROM_META) !== '') {
        $review = $held;
    } else {
        return;
    }
    if (!current_user_can('edit_shop_orders')) {
        if ($from === 'on-hold' && $to === 'processing') {
            commerceflow_set_status_quietly($order, 'on-hold',
                __('AgentReady: the payment is confirmed, but a person still has to check this order.', 'commerceflow'));
        }
        return;
    }
    $order->delete_meta_data(COMMERCEFLOW_HELD_FROM_META);
    if (in_array($to, ['processing', 'completed'], true)) {
        $order->update_meta_data(COMMERCEFLOW_SHOP_DECISION_META, $review . ':approved');
    }
    $order->save_meta_data();
}

/**
 * Puts a paid order on hold while a person looks at it. Safe to call twice.
 *
 * @param WP_REST_Request $request
 * @return WP_REST_Response|WP_Error
 */
function commerceflow_hold_order($request)
{
    if (!function_exists('wc_get_order')) {
        return new WP_Error('commerceflow_woocommerce_inactive', 'WooCommerce is not active.', ['status' => 503]);
    }
    $order = wc_get_order((int) $request['order_id']);
    if (!$order || $order->get_type() !== 'shop_order') {
        return new WP_Error('commerceflow_order_not_found', 'Order not found.', ['status' => 404]);
    }
    $review = (string) (int) $request['review_id'];
    // Only a paid order that is about to be packed. The second check keeps a later retry from holding it again after
    // the shop's staff have released it.
    if ($order->has_status('processing') && (string) $order->get_meta(COMMERCEFLOW_HOLD_META) !== $review) {
        $order->update_meta_data(COMMERCEFLOW_HOLD_META, $review);
        $order->update_meta_data(COMMERCEFLOW_HELD_FROM_META, 'processing');
        $note = sprintf(__('AgentReady: do not send this order yet. A person checks it first (review #%s).', 'commerceflow'), $review);
        if (!commerceflow_set_status_quietly($order, 'on-hold', $note)) {
            return new WP_Error('commerceflow_hold_failed', 'Could not put the order on hold.', ['status' => 503]);
        }
    }
    return new WP_REST_Response(['order_status' => $order->get_status()], 200);
}

/** Ends a hold after an approval, but only the hold of this review and only while the order is still on hold. */
function commerceflow_release_order(WC_Order $order, string $review): bool
{
    $from = (string) $order->get_meta(COMMERCEFLOW_HELD_FROM_META);
    if ($from !== 'processing' || !$order->has_status('on-hold') || (string) $order->get_meta(COMMERCEFLOW_HOLD_META) !== $review) {
        return true;
    }
    $order->delete_meta_data(COMMERCEFLOW_HELD_FROM_META);
    return commerceflow_set_status_quietly($order, $from, __('AgentReady: approved, this order can be sent.', 'commerceflow'));
}

/** Cancels a rejected order that is not sent yet. WooCommerce puts the products back into stock by itself. */
function commerceflow_cancel_order(WC_Order $order, string $review): bool
{
    if (!$order->has_status(['pending', 'processing', 'on-hold']) || (string) $order->get_meta(COMMERCEFLOW_REJECTED_META) === $review) {
        return true;
    }
    $order->update_meta_data(COMMERCEFLOW_REJECTED_META, $review);
    $order->delete_meta_data(COMMERCEFLOW_HELD_FROM_META);
    return commerceflow_set_status_quietly($order, 'cancelled', __('AgentReady: rejected, do not send this order. If the customer has paid, return the money here.', 'commerceflow'));
}

/**
 * @param WP_REST_Request $request
 * @return WP_REST_Response|WP_Error
 */
function commerceflow_add_review_note($request)
{
    if (!function_exists('wc_get_order')) {
        return new WP_Error('commerceflow_woocommerce_inactive', 'WooCommerce is not active.', ['status' => 503]);
    }

    $marker = (string) $request['marker'];
    $note = sanitize_textarea_field((string) $request['note']);
    $cancel = (bool) $request['cancel_order'];
    if (!preg_match(COMMERCEFLOW_NOTE_MARKER, $marker)) {
        return new WP_Error('commerceflow_bad_marker', 'The marker must look like [CommerceFlow review #123].', ['status' => 400]);
    }
    if (strpos($note, $marker) !== 0 || strlen($note) > COMMERCEFLOW_NOTE_MAX_BYTES) {
        return new WP_Error('commerceflow_bad_note', 'The note must start with its marker and be at most 6000 bytes.', ['status' => 400]);
    }

    $release = (bool) $request['release_order'];
    $summary = $cancel || $release ? commerceflow_parse_review_note($note) : null;
    if ($cancel && ($summary === null || $summary['decision'] !== 'Rejected')) {
        return new WP_Error('commerceflow_cancel_requires_rejection', 'Cancelling requires a rejection note.', ['status' => 400]);
    }
    if ($release && ($summary === null || $summary['decision'] !== 'Approved')) {
        return new WP_Error('commerceflow_release_requires_approval', 'A release requires an approval note.', ['status' => 400]);
    }

    $order = wc_get_order((int) $request['order_id']);
    if (!$order || $order->get_type() !== 'shop_order') {
        return new WP_Error('commerceflow_order_not_found', 'Order not found.', ['status' => 404]);
    }

    if ($release && !commerceflow_release_order($order, $summary['id'])) {
        return new WP_Error('commerceflow_release_failed', 'Could not release the order.', ['status' => 503]);
    }
    if ($cancel && !commerceflow_cancel_order($order, $summary['id'])) {
        return new WP_Error('commerceflow_cancel_failed', 'Could not cancel the order.', ['status' => 503]);
    }

    foreach (wc_get_order_notes(['order_id' => $order->get_id()]) as $existing) {
        if (strpos((string) $existing->content, $marker) === 0) {
            return new WP_REST_Response([
                'note_id' => (int) $existing->id, 'created' => false,
                'order_status' => $order->get_status(), 'cancel_acknowledged' => $cancel,
            ], 200);
        }
    }

    // false: a private note for the shop's staff. A customer note would email the customer.
    $note_id = $order->add_order_note($note, false);
    if (!$note_id) {
        return new WP_Error('commerceflow_note_failed', 'Could not add the note.', ['status' => 500]);
    }
    return new WP_REST_Response([
        'note_id' => (int) $note_id, 'created' => true,
        'order_status' => $order->get_status(), 'cancel_acknowledged' => $cancel,
    ], 201);
}
