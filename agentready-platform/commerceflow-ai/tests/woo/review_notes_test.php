<?php
/** Runs the review notes plugin without WordPress: small stand-ins for the functions that it calls. */

const ABSPATH = '/';
$filters = [];
$orders = [];
$mails = [];
$person = false; // is a person of the shop's staff signed in?
$follow = null;
function add_action($name, $callback, ...$rest) { global $follow; if ($name === 'woocommerce_order_status_changed') { $follow = $callback; } }
function remove_action($name, ...$rest) { global $follow; if ($name === 'woocommerce_order_status_changed') { $follow = null; } }
function current_user_can($cap) { global $person; return $person && $cap === 'edit_shop_orders'; }
function add_filter($name, $callback, $priority = 10) { global $filters; $filters[$name] = true; }
function remove_filter($name, $callback, $priority = 10) { global $filters; unset($filters[$name]); }
function __($text, $domain = '') { return $text; }
function sanitize_textarea_field($text) { return $text; }
function wc_get_order($id) { global $orders; return $orders[$id] ?? false; }
function wc_get_order_notes($args) { global $orders; return $orders[$args['order_id']]->notes; }

class WP_Error { public function __construct(public $code, public $message, public $data = []) {} }
class WP_REST_Response { public function __construct(public $data, public $status) {} }
class WC_Order
{
    public array $notes = [];
    private array $meta = [];
    public function __construct(private int $id, private string $status) {}
    public function get_id() { return $this->id; }
    public function get_type() { return 'shop_order'; }
    public function get_status() { return $this->status; }
    public function has_status($status) { return in_array($this->status, (array) $status, true); }
    public function get_meta($key) { return $this->meta[$key] ?? ''; }
    public function update_meta_data($key, $value) { $this->meta[$key] = $value; }
    public function delete_meta_data($key) { unset($this->meta[$key]); }
    public function save_meta_data() {}
    public function add_order_note($note, $customer) { $this->notes[] = (object) ['id' => count($this->notes) + 1, 'content' => $note]; return count($this->notes); }
    public function update_status($status, $note, $manual)
    {
        global $filters, $mails, $follow;
        $from = $this->status;
        foreach (['on-hold' => 'customer_on_hold_order', 'processing' => 'customer_processing_order', 'cancelled' => 'customer_cancelled_order'] as $for => $mail) {
            if ($status === $for && !isset($filters['woocommerce_email_enabled_' . $mail])) {
                $mails[] = $mail;
            }
        }
        $this->status = $status;
        if ($note !== '') {
            $this->add_order_note($note, false);
        }
        if ($follow) {
            $follow($this->id, $from, $status, $this);
        }
        return true;
    }
}

require __DIR__ . '/../../woo/mu-plugins/commerceflow-review-notes.php';

function check(string $what, bool $ok): void
{
    if (!$ok) {
        fwrite(STDERR, "FAILED: $what\n");
        exit(1);
    }
}
function note(string $decision, int $review = 7): array
{
    $marker = "[CommerceFlow review #$review]";
    return ['marker' => $marker, 'note' => "$marker $decision by Anna on 2026-12-24 10:00 UTC.\nReason: checked", 'cancel_order' => false, 'release_order' => false];
}

$orders[1] = new WC_Order(1, 'processing');
$hold = fn (int $order, int $review) => commerceflow_hold_order(['order_id' => $order, 'review_id' => $review]);
check('a paid order is held', $hold(1, 7)->data['order_status'] === 'on-hold' && $orders[1]->get_status() === 'on-hold');
check('holding twice adds one note', $hold(1, 7) && count($orders[1]->notes) === 1);

$approve = fn (int $order, int $review = 7) => commerceflow_add_review_note(['order_id' => $order, 'release_order' => true] + note('Approved', $review));
check('another review cannot release it', $approve(1, 8)->status === 201 && $orders[1]->get_status() === 'on-hold');
check('the approval releases it', $approve(1)->status === 201 && $orders[1]->get_status() === 'processing');
check('a late retry does not hold it again', $hold(1, 7)->data['order_status'] === 'processing');
check('the customer got no e-mail', $mails === [] && $filters === []);

$orders[1]->update_status('on-hold', '', true); // the staff hold it for their own reason
$approve(1);
check('a hold of the staff stays', $orders[1]->get_status() === 'on-hold');

foreach (['completed', 'pending', 'cancelled'] as $id => $status) {
    $orders[$id + 10] = new WC_Order($id + 10, $status);
    check("$status stays", $hold($id + 10, 9)->data['order_status'] === $status);
}
$refused = commerceflow_add_review_note(['order_id' => 1, 'release_order' => true] + note('Rejected', 9));
check('a rejection releases nothing', $refused instanceof WP_Error && $refused->data['status'] === 400);

$reject = fn (int $order, int $review) => commerceflow_add_review_note(['order_id' => $order, 'cancel_order' => true] + note('Rejected', $review));
$mails = [];
$orders[2] = new WC_Order(2, 'processing');
$hold(2, 3);
$rejected = $reject(2, 3);
check('a rejection cancels the order', $rejected->status === 201 && $rejected->data['cancel_acknowledged'] && $rejected->data['order_status'] === 'cancelled');
check('the customer gets no e-mail about it', $mails === []);
check('an approval cancels nothing', commerceflow_add_review_note(['order_id' => 2, 'cancel_order' => true] + note('Approved', 3)) instanceof WP_Error);
$orders[3] = new WC_Order(3, 'completed');
check('an order that is already sent stays', $reject(3, 4)->data['order_status'] === 'completed');

// The other way round: what the staff do in WooCommerce is a decision, what a payment service does is not.
$decision = fn (int $order) => $GLOBALS['orders'][$order]->get_meta('commerceflow_shop_decision');
$person = true;
$orders[2]->update_status('processing', '', true);
check('the staff open a rejected order again', $decision(2) === '3:approved');
check('a late retry does not cancel it again', $reject(2, 3)->data['order_status'] === 'processing');

$orders[4] = new WC_Order(4, 'processing');
$hold(4, 5);
$person = false;
$orders[4]->update_status('processing', '', false);
check('a late payment message does not end the hold', $orders[4]->get_status() === 'on-hold' && $decision(4) === '');
$person = true;
$orders[4]->update_status('completed', '', true);
check('the staff send a held order', $orders[4]->get_status() === 'completed' && $decision(4) === '5:approved');

$orders[5] = new WC_Order(5, 'on-hold');
$orders[5]->update_status('processing', '', true);
check('an order that nobody held carries no decision', $decision(5) === '');
check('an unknown order is reported', $hold(99, 1) instanceof WP_Error);
echo "ok\n";
