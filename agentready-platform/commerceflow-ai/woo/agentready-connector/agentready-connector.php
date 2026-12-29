<?php
/**
 * Plugin Name: AgentReady Connector
 * Description: See what your shop really earns: profit, bills, VAT and the next steps. Sends sales lines, prices and stock to your AgentReady panel when you allow it. No customer data.
 * Version: 0.8.0
 * Requires at least: 6.5
 * Requires PHP: 8.1
 * Requires Plugins: woocommerce
 * License: GPL-2.0-or-later
 * License URI: https://www.gnu.org/licenses/gpl-2.0.html
 * Text Domain: agentready-connector
 * Domain Path: /languages
 */

defined( 'ABSPATH' ) || exit;

final class AgentReady_Connector {
    private const OPTION = 'agentready_connector_settings';
    private const ACTION = 'agentready_connector_update';
    private const SYNC = 'agentready_connector_sync';
    private const STATE = 'agentready_connector_catalog_state';
    private const ORDERS = 'agentready_connector_order_state';
    private const PAGE   = 'agentready-connector';
    private const CODE   = 'agentready_connector_code';
    private const NOTICE = 'agentready_connector_notice';
    private const SALES  = array( 'processing', 'completed', 'refunded' );
    private const DAYS   = 400;  // 13 months: a whole year and the month that runs now
    private const PRODUCT_LIMIT = 5000;
    private const SUMMARY = 'agentready_connector_summary';

    public static function menu(): void {
        $page = add_submenu_page( 'woocommerce', __( 'AgentReady', 'agentready-connector' ),
            __( 'AgentReady', 'agentready-connector' ), 'manage_woocommerce', self::PAGE, array( self::class, 'screen' ) );
        add_action( 'admin_enqueue_scripts', static function ( $hook ) use ( $page ) {
            if ( $hook === $page ) {
                wp_register_style( 'agentready-connector', false, array(), '0.8.0' );
                wp_enqueue_style( 'agentready-connector' );
                wp_add_inline_style( 'agentready-connector', self::STYLE );
            }
        } );
    }

    // The colours of the panel, only on the page of this plugin.
    private const STYLE = '.ar-top{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:16px;padding:22px 26px;border-radius:16px;background:#241c33;color:#fff;max-width:1060px;box-sizing:border-box}
.ar-top h2{color:#fff;font-size:24px;line-height:1.2;padding:0}.ar-top p{color:#d9d2e8;font-size:14px;max-width:60ch}.ar-top .button{background:#d3c7fa;border-color:#d3c7fa;color:#241c33;font-weight:600;font-size:15px;padding:6px 22px;border-radius:10px}.ar-top .button:hover,.ar-top .button:focus{background:#fff;border-color:#fff;color:#241c33}
.ar-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px;padding-block:16px;max-width:1060px}.ar-cards>div{padding:18px 20px;border-radius:14px;background:#fff;border:1px solid #e1dbec}.ar-cards b{display:block;font-size:26px;line-height:1.3;font-variant-numeric:tabular-nums}.ar-cards span{color:#5d5670}.ar-cards .ar-now{background:#bfe0f8;border-color:#bfe0f8}.ar-cards .ar-more{background:#d3c7fa;border-color:#d3c7fa}.ar-cards .ar-tax{background:#ead8bd;border-color:#ead8bd}.ar-cards .ar-now span,.ar-cards .ar-more span,.ar-cards .ar-tax span{color:#241c33}';

    private static function can_read(): bool {
        return current_user_can( 'manage_woocommerce' ) && current_user_can( 'read_private_shop_orders' );
    }

    public static function disconnect(): void {
        $settings = get_option( self::OPTION, array() );
        if ( ! empty( $settings['orders'] ) ) {
            self::forget_orders();
        }
        if ( $settings ) {
            $settings['owner'] = 0;
            unset( $settings['catalog'], $settings['orders'] );
            update_option( self::OPTION, $settings, false );
        }
        delete_option( self::ORDERS );
        delete_option( self::CODE );
        delete_transient( self::SUMMARY );
        wp_unschedule_hook( self::SYNC );
    }

    /**
     * The address of the panel for this person, or '' when AgentReady does not answer. It works once and for one minute.
     * The panel signs in only somebody who signed in there with a password before and agreed to it.
     */
    public static function panel_link(): string {
        if ( ! self::can_read() || ! self::connected() || ! self::destination() ) {
            return '';
        }
        $person = wp_get_current_user();
        list( $code, $reply ) = self::request( 'POST', '/open', wp_json_encode( array(
            'wp_user' => (int) $person->ID, 'wp_name' => mb_substr( (string) $person->display_name, 0, 120 ),
        ), JSON_THROW_ON_ERROR ), 10 );
        $url = is_string( $reply['url'] ?? null ) ? $reply['url'] : '';
        return 201 === $code && preg_match( '~^(https://[a-z0-9.:-]+|http://localhost(:[0-9]+)?)/open#[A-Za-z0-9_-]{20,200}$~iD', $url ) ? $url : '';
    }

    /** A few totals of this month from the panel, asked at most every five minutes. Null: no answer. */
    public static function summary(): ?array {
        $kept = get_transient( self::SUMMARY );
        if ( is_array( $kept ) ) {
            return $kept;
        }
        list( $code, $reply ) = self::destination() ? self::request( 'GET', '/summary', '', 8 ) : array( 0, array() );
        if ( 200 !== $code || ! isset( $reply['sales'], $reply['profit'], $reply['orders'] ) ) {
            return null;
        }
        set_transient( self::SUMMARY, $reply, 5 * MINUTE_IN_SECONDS );
        return $reply;
    }

    /**
     * One paste connects the shop: the code holds the address, the store number and the key. Returns what is wrong, or ''.
     * The person allows both kinds of data with one tick, next to the list of what is sent.
     */
    private static function use_code( string $text, bool $agreed ): string {
        if ( ! $agreed ) {
            return 'agree';
        }
        if ( 'PLN' !== get_woocommerce_currency() ) {
            return 'currency';
        }
        $part = preg_match( '/^AR1-([A-Za-z0-9_-]{40,800})$/D', (string) preg_replace( '/\s+/', '', $text ), $found )
            ? json_decode( (string) base64_decode( strtr( $found[1], '-_', '+/' ) ), true ) : null; // phpcs:ignore -- not hidden code, only one line instead of three.
        if ( ! is_array( $part ) || array_filter( array( 'url', 'store', 'key' ), static fn( $name ) => ! is_string( $part[ $name ] ?? null ) ) ) {
            return 'code';
        }
        update_option( self::CODE, array( 'AR_CATALOG_URL' => $part['url'], 'AR_CATALOG_STORE_ID' => $part['store'], 'AR_CATALOG_KEY' => $part['key'] ), false );
        $destination = self::destination();
        if ( ! $destination || ( ! wp_next_scheduled( self::SYNC ) && ! wp_schedule_event( time() + 60, 'hourly', self::SYNC ) ) ) {
            delete_option( self::CODE );
            return 'code';
        }
        $costs = is_callable( array( '\\Automattic\\WooCommerce\\Utilities\\FeaturesUtil', 'feature_is_enabled' ) )
            && \Automattic\WooCommerce\Utilities\FeaturesUtil::feature_is_enabled( 'cost_of_goods_sold' );
        delete_option( self::STATE );
        delete_option( self::ORDERS );
        update_option( self::OPTION, array(
            'owner' => get_current_user_id(), 'currency' => 'PLN', 'cost' => $costs ? 'cogs' : 'missing', 'pricing' => 'None',
            'catalog' => $destination, 'orders' => $destination,
        ), false );
        self::sync(); // the person is waiting in the panel for the first products and orders
        return '';
    }

    public static function configure( string $operation, array $input ): bool {
        if ( ! current_user_can( 'manage_woocommerce' ) ) {
            return false;
        }
        if ( in_array( $operation, array( 'enable_catalog', 'disable_catalog', 'enable_orders', 'disable_orders', 'send_now' ), true ) ) {
            $settings = get_option( self::OPTION, array() );
            if ( ! self::can_read() || get_current_user_id() !== ( $settings['owner'] ?? 0 ) ) {
                return false;
            }
            if ( 'send_now' === $operation ) {
                $state = get_option( self::STATE, array() );
                if ( empty( $state['done'] ) ) {
                    delete_option( self::STATE );
                }
                self::sync();
                return true;
            }
            list( $action, $part ) = explode( '_', $operation );
            if ( 'enable' === $action ) {
                $destination = self::destination();
                if ( ! $destination || 'PLN' !== get_woocommerce_currency() ||
                    ( ! wp_next_scheduled( self::SYNC ) && ! wp_schedule_event( time() + 60, 'hourly', self::SYNC ) ) ) {
                    return false;
                }
                $settings[ $part ] = $destination;
            } else {
                if ( 'orders' === $part && ! self::forget_orders() ) {
                    set_transient( self::NOTICE, 'orders_kept', MINUTE_IN_SECONDS );
                }
                unset( $settings[ $part ] );
                delete_option( 'orders' === $part ? self::ORDERS : self::STATE );
                if ( empty( $settings['catalog'] ) && empty( $settings['orders'] ) ) {
                    wp_unschedule_hook( self::SYNC );
                }
            }
            update_option( self::OPTION, $settings, false );
            return get_option( self::OPTION ) === $settings;
        }
        if ( 'disconnect' === $operation ) {
            self::disconnect();
            return ! self::connected();
        }
        if ( 'erase' === $operation && ! self::connected() && isset( $input['confirm_erase'] ) ) {
            delete_option( self::STATE );
            delete_option( self::ORDERS );
            return delete_option( self::OPTION );
        }
        if ( 'use_code' === $operation && ! self::connected() && self::can_read() ) {
            $problem = self::use_code( is_string( $input['code'] ?? null ) ? $input['code'] : '', isset( $input['agree'] ) );
            set_transient( self::NOTICE, '' === $problem ? 'connected' : $problem, MINUTE_IN_SECONDS );
            return true;
        }
        if ( 'connect' !== $operation || self::connected() || ! self::can_read()
            || ( $input['currency'] ?? '' ) !== get_woocommerce_currency()
            || ! in_array( $input['cost'] ?? '', array( 'missing', 'cogs' ), true )
            || ! is_string( $input['pricing'] ?? null ) ) {
            return false;
        }
        $pricing = sanitize_text_field( $input['pricing'] );
        if ( '' === $pricing || strlen( $pricing ) > 160 ) {
            return false;
        }
        return update_option( self::OPTION, array(
            'owner' => get_current_user_id(), 'currency' => get_woocommerce_currency(),
            'cost' => $input['cost'], 'pricing' => $pricing,
        ), false );
    }

    private static function connected(): bool {
        return ! empty( get_option( self::OPTION, array() )['owner'] );
    }

    /** Address, store number and key: from the pasted code, or from wp-config.php or the server environment. */
    private static function config( string $name ): string {
        $code = get_option( self::CODE, array() );
        return isset( $code[ $name ] ) ? (string) $code[ $name ] : trim( (string) ( defined( $name ) ? constant( $name ) : getenv( $name ) ) );
    }

    private static function destination(): string {
        $base = rtrim( self::config( 'AR_CATALOG_URL' ), '/' );
        $id   = self::config( 'AR_CATALOG_STORE_ID' );
        if ( ! preg_match( '~^https://[a-z0-9.-]+$~iD', $base ) || ! preg_match( '/^[1-9][0-9]{0,18}$/D', $id )
            || strlen( self::config( 'AR_CATALOG_KEY' ) ) < 32 ) {
            return '';
        }
        return $base . '/stores/' . $id . '/insights/v1';
    }

    /** Returns array( HTTP status or 0, decoded body ). */
    private static function request( string $method, string $path, string $body = '', int $seconds = 20 ): array {
        $response = wp_safe_remote_request( self::destination() . $path, array(
            'method' => $method, 'timeout' => $seconds, 'redirection' => 0, 'limit_response_size' => 4096,
            'headers' => array( 'Content-Type' => 'application/json', 'X-AgentReady-Catalog' => self::config( 'AR_CATALOG_KEY' ) ),
            'body' => $body,
        ) );
        $reply = json_decode( wp_remote_retrieve_body( $response ), true );
        return array( (int) wp_remote_retrieve_response_code( $response ), is_array( $reply ) ? $reply : array() );
    }

    /** AgentReady accepts simple codes only. Other products are sent under their WooCommerce number. */
    private static function code( string $sku, int $id ): string {
        return preg_match( '/^(?!woo-id-)[A-Za-z0-9_-]{1,40}$/D', $sku ) ? $sku : 'woo-id-' . $id;
    }

    /** The product name, plus the shop's own SKU when it could not be used as the code. */
    private static function label( string $name, string $sku = '' ): string {
        $sku  = '' === $sku || self::code( $sku, 0 ) === $sku ? '' : ' · ' . mb_substr( $sku, 0, 60 );
        $name = trim( wp_strip_all_tags( $name ) );
        return mb_substr( $name, 0, 120 - mb_strlen( $sku ) ) . $sku;
    }

    private static function grosz( $amount ): int {
        return (int) round( 100 * (float) $amount );
    }

    /** One unusable product must not stop the others: it is left out and named on the settings screen. */
    private static function snapshot( string $day ): array {
        $items   = array();
        $skipped = array();
        $count   = 0;
        foreach ( array( 'simple', 'variation' ) as $type ) {
            $page = 1;
            do {
                $products = wc_get_products( array(
                    'status' => 'publish', 'type' => $type, 'limit' => 100, 'page' => $page++, 'orderby' => 'ID', 'order' => 'ASC',
                ) );
                foreach ( $products as $product ) {
                    $id     = $product->get_id();
                    $parent = $product->get_parent_id();
                    if ( $parent && 'publish' !== get_post_status( $parent ) ) {
                        continue;
                    }
                    $price  = $product->get_price();
                    $code   = self::code( (string) $product->get_sku( 'edit' ), $id );
                    $reason = ! is_numeric( $price ) || $price < 0 ? 'price' : ( isset( $items[ $code ] ) ? 'duplicate' : ( count( $items ) >= self::PRODUCT_LIMIT ? 'limit' : '' ) );
                    if ( $reason ) {
                        ++$count;
                        if ( 'limit' !== $reason && count( $skipped ) < 20 ) {
                            $skipped[ $parent ? $parent : $id ] = $reason;
                        }
                        continue;
                    }
                    // Without stock tracking, or with backorders, a shop keeps selling: do not claim a stock limit.
                    $stock = $product->managing_stock() && ! $product->backorders_allowed() ? max( 0, (int) $product->get_stock_quantity() ) : null;
                    $items[ $code ] = array(
                        'net_unit_price' => self::grosz( wc_get_price_excluding_tax( $product ) ),
                        'stock' => $product->is_in_stock() ? $stock : 0,
                        'label' => self::label( $product->get_name(), (string) $product->get_sku( 'edit' ) ),
                    );
                }
                $more = 100 === count( $products );
                unset( $products );
                if ( function_exists( 'wp_cache_flush_runtime' ) ) {
                    wp_cache_flush_runtime();
                }
            } while ( $more );
        }
        return array(
            'body' => $items ? wp_json_encode( array( 'source' => 'snapshot', 'currency' => 'PLN', 'day' => $day, 'items' => (object) $items ), JSON_THROW_ON_ERROR ) : '',
            'sent' => count( $items ), 'skipped' => $skipped, 'skipped_count' => $count,
        );
    }

    /** Settings for a background run, or null when the person who connected can no longer read this shop. */
    private static function active( string $part ): ?array {
        $settings = get_option( self::OPTION, array() );
        $url      = self::destination();
        $allowed  = $url && ( $settings[ $part ] ?? '' ) === $url && ! empty( $settings['owner'] )
            && user_can( $settings['owner'], 'manage_woocommerce' ) && user_can( $settings['owner'], 'read_private_shop_orders' )
            && function_exists( 'wc_get_products' ) && 'PLN' === get_woocommerce_currency() && 'PLN' === $settings['currency'];
        return $allowed ? $settings : null;
    }

    public static function sync(): void {
        self::sync_catalog();
        self::sync_orders();
    }

    private static function sync_catalog(): void {
        $settings = self::active( 'catalog' );
        if ( ! $settings ) {
            return;
        }
        $url   = self::destination();
        $day   = wp_date( 'Y-m-d' );
        $state = get_option( self::STATE, array() );
        if ( ( $state['day'] ?? '' ) !== $day || ( $state['destination'] ?? '' ) !== $url ) {
            $state = array( 'day' => $day, 'destination' => $url, 'attempts' => 0 );
        }
        if ( ! empty( $state['done'] ) || $state['attempts'] >= 3 ) {
            return;
        }
        ++$state['attempts'];
        try {
            if ( empty( $state['body'] ) ) {
                $state = array_merge( $state, self::snapshot( $day ) );
                if ( ! $state['body'] ) {
                    $state['error'] = 'empty';
                    update_option( self::STATE, $state, false );
                    return;
                }
            }
            update_option( self::STATE, $state, false );
            if ( get_option( self::OPTION ) !== $settings || get_option( self::STATE ) !== $state ) {
                return;
            }
            list( $code, $ack ) = self::request( 'PUT', '/catalog/daily', $state['body'] );
            // 409: the server already holds this day. The first snapshot of a day counts.
            if ( 409 === $code || ( 200 === $code && ( $ack['day'] ?? '' ) === $day && ( $ack['items'] ?? 0 ) === $state['sent'] ) ) {
                $state['done'] = true;
                unset( $state['body'], $state['error'] );
            } else {
                $state['error'] = $code;
                if ( $code >= 400 && $code < 500 && ! in_array( $code, array( 408, 429 ), true ) ) {
                    $state['attempts'] = 3;
                    unset( $state['body'] );
                }
            }
        } catch ( Throwable $error ) {
            $state['error'] = 'failed';
        }
        update_option( self::STATE, $state, false );
    }

    /** Sales lines without names, addresses, e-mails, notes or payment details. Null: not usable. */
    private static function order_row( WC_Order $order ): ?array {
        $created = $order->get_date_created();
        if ( ! $created || 'PLN' !== $order->get_currency() ) {
            return null;
        }
        $with_cost = 'cogs' === ( get_option( self::OPTION, array() )['cost'] ?? '' );
        $lines     = array();
        foreach ( $order->get_items( 'line_item' ) as $item ) {
            $quantity = $item->get_quantity();
            if ( $quantity < 1 || (int) $quantity != $quantity ) { // phpcs:ignore -- "2" and 2.0 are whole numbers.
                return null;
            }
            $id      = $item->get_variation_id() ? $item->get_variation_id() : $item->get_product_id();
            $product = $item->get_product();
            $cost    = $with_cost && is_callable( array( $item, 'get_cogs_value' ) ) ? (float) $item->get_cogs_value( 'edit' ) : 0;
            $lines[] = array(
                'line_id' => (string) $item->get_id(),
                'sku' => $product ? self::code( (string) $product->get_sku( 'edit' ), $id ) : 'woo-id-' . $id,
                'label' => self::label( $item->get_name(), $product ? (string) $product->get_sku( 'edit' ) : '' ), 'qty' => (int) $quantity,
                'net_sales' => self::grosz( $item->get_total() ),
                'unit_cost' => $cost > 0 ? self::grosz( $cost / $quantity ) : null,
            );
        }
        if ( ! $lines ) {
            return null;
        }
        $extra = (float) $order->get_shipping_total();
        foreach ( $order->get_items( 'fee' ) as $fee ) {
            $extra += (float) $fee->get_total();
        }
        $unassigned = $extra < 0;
        $refunds    = array();
        foreach ( $order->get_refunds() as $refund ) {
            $at       = $refund->get_date_created()->date( 'c' );
            $rows     = array();
            $placed   = 0.0;
            $delivery = 0.0;
            foreach ( $refund->get_items( array( 'line_item', 'shipping', 'fee' ) ) as $credit ) {
                $amount  = abs( (float) $credit->get_total() );
                $placed += $amount + abs( (float) $credit->get_total_tax() );
                if ( 'line_item' !== $credit->get_type() ) {
                    $delivery += $amount;
                    continue;
                }
                $rows[] = array(
                    'refund_id' => (string) $refund->get_id(), 'line_id' => (string) absint( $credit->get_meta( '_refunded_item_id', true ) ),
                    'occurred_at' => $at, 'qty' => (int) abs( $credit->get_quantity() ), 'amount' => self::grosz( $amount ), 'shipping' => 0,
                );
            }
            if ( $delivery > 0 ) {
                if ( ! $rows ) {
                    $rows[] = array( 'refund_id' => (string) $refund->get_id(), 'line_id' => $lines[0]['line_id'], 'occurred_at' => $at, 'qty' => 0, 'amount' => 0, 'shipping' => 0 );
                }
                $rows[0]['shipping'] = self::grosz( $delivery );
            }
            // A free-amount refund names no product. AgentReady lists that order separately instead of guessing.
            $unassigned = $unassigned || abs( abs( (float) $refund->get_amount() ) - $placed ) > 0.02;
            $refunds    = array_merge( $refunds, $rows );
        }
        return array(
            'order_id' => (string) $order->get_id(), 'occurred_at' => $created->date( 'c' ), 'status' => $order->get_status(),
            'shipping' => max( 0, self::grosz( $extra ) ), 'charged' => max( 0, self::grosz( $order->get_total() ) ),
            'lines' => $lines, 'refunds' => $refunds, 'refund_unassigned' => $unassigned,
        );
    }

    /** Sends one batch. A refused batch is halved until the refused order is alone. Returns an error or ''. No answer is
     *  the error '0', which PHP counts as false: always compare with ''. */
    private static function push( array $rows, array $removed, array &$refused ): string {
        if ( ! $rows && ! $removed ) {
            return '';
        }
        $body = wp_json_encode( array( 'currency' => 'PLN', 'orders' => $rows, 'removed' => $removed ), JSON_THROW_ON_ERROR );
        list( $code, $ack ) = self::request( 'PUT', '/orders', $body );
        if ( 200 === $code && ( $ack['orders'] ?? -1 ) === count( $rows ) ) {
            return '';
        }
        if ( 422 !== $code ) {
            return (string) $code;
        }
        if ( count( $rows ) + count( $removed ) < 2 ) {
            $refused[] = $rows ? $rows[0]['order_id'] : $removed[0];
            return '';
        }
        if ( ! $rows || $removed ) {
            $error = self::push( $rows, array(), $refused );
            foreach ( '' !== $error ? array() : $removed as $id ) {
                $error = '' !== $error ? $error : self::push( array(), array( $id ), $refused );
            }
            return $error;
        }
        $half  = intdiv( count( $rows ), 2 );
        $error = self::push( array_slice( $rows, 0, $half ), array(), $refused );
        return '' !== $error ? $error : self::push( array_slice( $rows, $half ), array(), $refused );
    }

    /** First run: orders of the last 13 months. Later runs: orders changed since the last run, so refunds follow. */
    private static function sync_orders(): void {
        if ( ! self::active( 'orders' ) ) {
            return;
        }
        $url   = self::destination();
        $state = get_option( self::ORDERS, array() );
        if ( ( $state['destination'] ?? '' ) !== $url ) {
            $state = array( 'destination' => $url, 'since' => time() - self::DAYS * DAY_IN_SECONDS, 'sent' => 0, 'refused' => array(), 'last' => '' );
        } elseif ( ( $state['days'] ?? 60 ) < self::DAYS ) { // an older version sent less: send the rest once
            $state['since'] = time() - self::DAYS * DAY_IN_SECONDS;
        }
        $state['days'] = self::DAYS;
        $statuses = array_values( array_diff( array_keys( wc_get_order_statuses() ), array( 'wc-checkout-draft' ) ) );
        $stop     = microtime( true ) + 20;
        $state['error'] = '';
        try {
            do {
                $orders = wc_get_orders( array(
                    'type' => 'shop_order', 'status' => array_merge( $statuses, array( 'trash' ) ), 'limit' => 100, 'orderby' => 'modified', 'order' => 'ASC',
                    'date_modified' => '>=' . $state['since'], 'date_created' => '>=' . ( time() - self::DAYS * DAY_IN_SECONDS ),
                ) );
                $rows    = array();
                $removed = array();
                $refused = array();
                $newest  = $state['since'];
                foreach ( $orders as $order ) {
                    $newest = max( $newest, $order->get_date_modified() ? $order->get_date_modified()->getTimestamp() : 0 );
                    $row    = $order->has_status( self::SALES ) ? self::order_row( $order ) : null;
                    if ( $row ) {
                        $rows[] = $row;
                        continue;
                    }
                    $removed[] = (string) $order->get_id();
                    if ( $order->has_status( self::SALES ) ) {
                        $refused[] = (string) $order->get_id();
                    }
                }
                $mark = md5( (string) wp_json_encode( array( $rows, $removed ) ) );
                if ( $mark !== $state['last'] ) {
                    $state['error'] = self::push( $rows, $removed, $refused );
                    if ( '' !== $state['error'] ) {
                        break;
                    }
                    $state['sent'] += count( $rows ) - count( array_intersect( array_column( $rows, 'order_id' ), $refused ) );
                    $state['last']  = $mark;
                }
                $state['refused'] = array_slice( array_unique( array_merge( $state['refused'], $refused ) ), -20 );
                $full             = 100 === count( $orders );
                // A full page inside one second would repeat for ever: step over that second.
                $state['since'] = $full && $newest === $state['since'] ? $newest + 1 : $newest;
                $state['at']    = time();
                update_option( self::ORDERS, $state, false );
                if ( function_exists( 'wp_cache_flush_runtime' ) ) {
                    wp_cache_flush_runtime();
                }
            } while ( $full && microtime( true ) < $stop );
            if ( '' === $state['error'] && $full ) { // a big shop goes on in a minute, not in an hour
                wp_schedule_single_event( time() + MINUTE_IN_SECONDS, self::SYNC, array( 'more' ) );
            }
        } catch ( Throwable $error ) {
            $state['error'] = 'failed';
        }
        update_option( self::ORDERS, $state, false );
    }

    /** Asks the server to delete every order it received from this shop. */
    private static function forget_orders(): bool {
        return self::destination() && 200 === self::request( 'DELETE', '/orders' )[0];
    }

    public static function submit(): void {
        check_admin_referer( self::ACTION );
        $input = wp_unslash( $_POST );
        if ( 'open' === ( $input['operation'] ?? '' ) ) {
            $url = self::panel_link();
            if ( $url ) {
                wp_redirect( $url, 303 ); // phpcs:ignore WordPress.Security.SafeRedirect -- the panel is another site: its address comes from the server that the owner connected, and is checked above.
                exit;
            }
            set_transient( self::NOTICE, 'no_panel', MINUTE_IN_SECONDS );
            wp_safe_redirect( admin_url( 'admin.php?page=' . self::PAGE ) );
            exit;
        }
        if ( ! is_string( $input['operation'] ?? null ) || ! self::configure( sanitize_key( $input['operation'] ), $input ) ) {
            wp_die( esc_html__( 'Check permissions, currency, cost source and pricing plugin, then retry.', 'agentready-connector' ), '', array( 'response' => 403 ) );
        }
        wp_safe_redirect( admin_url( 'admin.php?page=' . self::PAGE . ( 'use_code' === $input['operation'] ? '' : '&tab=connection' ) ) );
        exit;
    }

    public static function preview(): array|WP_Error {
        $settings = get_option( self::OPTION, array() );
        if ( ! self::can_read() || ! self::connected() || get_current_user_id() !== $settings['owner'] ) {
            return new WP_Error( 'agentready_denied', __( 'Order lines unavailable. Connect as an authorized order reader to preview sales.', 'agentready-connector' ) );
        }
        if ( get_woocommerce_currency() !== $settings['currency'] ) {
            return new WP_Error( 'agentready_currency', __( 'Store currency changed. Disconnect and confirm the new currency.', 'agentready-connector' ) );
        }
        try {
            $orders = wc_get_orders( array( 'type' => 'shop_order', 'status' => array( 'wc-processing', 'wc-completed', 'wc-refunded' ),
                'limit' => 10, 'orderby' => 'date', 'order' => 'DESC' ) );
            $rows = array();
            $ids = array();
            foreach ( $orders as $order ) {
                if ( ! $order->has_status( array( 'processing', 'completed', 'refunded' ) ) ) {
                    continue;
                }
                $date = $order->get_date_created();
                $refunds = array();
                foreach ( $order->get_refunds() as $refund ) {
                    foreach ( $refund->get_items( 'line_item' ) as $credit ) {
                        $line = absint( $credit->get_meta( '_refunded_item_id', true ) );
                        $refunds[ $line ] = ( $refunds[ $line ] ?? 0 ) + abs( (float) $credit->get_total() );
                    }
                }
                $order_refund = $order->get_total_refunded();
                foreach ( $order->get_items( 'line_item' ) as $item ) {
                    $id = $item->get_variation_id() ?: $item->get_product_id();
                    $ids[ $id ] = $id;
                    $cost = 'cogs' === $settings['cost'] && is_callable( array( $item, 'get_cogs_value' ) )
                        ? $item->get_cogs_value( 'edit' ) : null;
                    $rows[] = array(
                        'order_id' => $order->get_id(), 'status' => $order->get_status(),
                        'quantity' => $item->get_quantity(),
                        'line_cost' => $cost > 0 ? wc_format_decimal( $cost ) : null,
                        'line_refund' => wc_format_decimal( $refunds[ $item->get_id() ] ?? 0 ),
                        'order_refund' => wc_format_decimal( $order_refund ),
                        'product' => $id, 'variation' => $item->get_variation_id(), 'line' => $item->get_id(),
                        'amount' => $item->get_total(), 'currency' => $order->get_currency(),
                        'date' => $date ? $date->date( 'Y-m-d' ) : null,
                    );
                }
            }
            $skus = array();
            if ( $ids ) {
                $products = wc_get_products( array( 'include' => array_values( $ids ), 'limit' => count( $ids ),
                    'type' => array_merge( array_keys( wc_get_product_types() ), array( 'variation' ) ) ) );
                foreach ( $products as $product ) {
                    $skus[ $product->get_id() ] = $product->get_sku( 'edit' );
                }
            }
            foreach ( $rows as $index => $row ) {
                $rows[ $index ]['sku'] = $skus[ $row['product'] ] ?? '';
                unset( $rows[ $index ]['product'] );
            }
            return $rows;
        } catch ( Throwable $error ) {
            return new WP_Error( 'agentready_read', __( 'Order preview failed. Check WooCommerce availability and retry.', 'agentready-connector' ) );
        }
    }

    private static function form( string $operation, bool $new_tab = false ): void {
        echo '<form method="post" action="' . esc_url( admin_url( 'admin-post.php' ) ) . '"' . ( $new_tab ? ' target="_blank"' : '' ) . '>';
        wp_nonce_field( self::ACTION );
        echo '<input type="hidden" name="action" value="' . esc_attr( self::ACTION ) . '">';
        echo '<input type="hidden" name="operation" value="' . esc_attr( $operation ) . '">';
    }

    private static function problem( $code ): string {
        switch ( (string) $code ) {
            case '':
                return '';
            case 'empty':
                return __( 'No product with a price was found.', 'agentready-connector' );
            case '0':
                return __( 'AgentReady did not answer. The next hourly run tries again.', 'agentready-connector' );
            case '401':
                return __( 'AgentReady refused the code. Disconnect here, create a new code in AgentReady and paste it.', 'agentready-connector' );
            case '403':
            case '404':
                return __( 'The code does not belong to this store, or its owner lost access.', 'agentready-connector' );
        }
        /* translators: %s: error code. */
        return sprintf( __( 'Sending failed (%s). The next hourly run tries again.', 'agentready-connector' ), $code );
    }

    /** What the last button did, in one sentence on top of the page. */
    private static function notice(): void {
        $texts = array(
            'connected' => __( 'Connected. Go back to AgentReady: your products and orders are arriving.', 'agentready-connector' ),
            'agree' => __( 'Tick the box to allow the sending, then press Connect.', 'agentready-connector' ),
            'currency' => __( 'AgentReady works with shops that sell in PLN. This shop uses another currency.', 'agentready-connector' ),
            'code' => __( 'This is not a complete code. Copy it again in AgentReady with the button "Copy the code".', 'agentready-connector' ),
            'no_panel' => __( 'AgentReady did not answer. Your shop works as usual. Try again in a minute.', 'agentready-connector' ),
            'orders_kept' => __( 'Sending stopped, but AgentReady did not confirm that it deleted the orders. Delete them in AgentReady.', 'agentready-connector' ),
        );
        $notice = (string) get_transient( self::NOTICE );
        delete_transient( self::NOTICE );
        if ( isset( $texts[ $notice ] ) ) {
            echo '<div class="notice ' . ( 'connected' === $notice ? 'notice-success' : 'notice-error' ) . '"><p>' . esc_html( $texts[ $notice ] ) . '</p></div>';
        }
    }

    private static function money( $grosz ): string {
        return number_format_i18n( (float) $grosz / 100, 2 ) . ' PLN';
    }

    /** What an owner wants to see first, and the way to the panel. Money is only for administrators. */
    private static function overview( array $settings ): void {
        $all  = current_user_can( 'manage_options' ) || get_current_user_id() === $settings['owner'];
        $data = self::summary();
        echo '<div class="ar-top"><div><h2>' . esc_html__( 'What does your shop really earn?', 'agentready-connector' ) . '</h2><p>'
            . esc_html__( 'The panel opens in a new tab. The first time you sign in with your password. After that WordPress can open it for you.', 'agentready-connector' ) . '</p></div>';
        self::form( 'open', true );
        echo '<button type="submit" class="button button-hero">' . esc_html__( 'Open the panel', 'agentready-connector' ) . '</button></form></div>';
        if ( ! $data ) {
            echo '<p>' . esc_html__( 'AgentReady did not answer. Your shop works as usual. Try again in a minute.', 'agentready-connector' ) . '</p>';
            return;
        }
        $cards   = array();
        $reviews = (int) ( $data['waiting']['reviews'] ?? 0 );
        $letters = (int) ( $data['waiting']['messages'] ?? 0 );
        if ( $reviews ) {
            $cards[] = array( 'ar-now', number_format_i18n( $reviews ), __( 'Orders that wait for your decision', 'agentready-connector' ) );
        }
        if ( $letters ) {
            $cards[] = array( 'ar-now', number_format_i18n( $letters ), __( 'Customers who wait for an answer', 'agentready-connector' ) );
        }
        $cards[] = array( '', number_format_i18n( (int) $data['orders'] ), __( 'Orders this month', 'agentready-connector' ) );
        if ( $all ) {
            $cards[] = array( '', self::money( $data['sales'] ), __( 'Sales this month, without VAT', 'agentready-connector' ) );
            $cards[] = array( '', self::money( $data['profit'] ), __( 'Profit this month, after all costs', 'agentready-connector' ) );
            if ( ! empty( $data['more_a_month'] ) ) {
                $cards[] = array( 'ar-more', '+' . self::money( $data['more_a_month'] ), __( 'More profit a month: see the steps in the panel', 'agentready-connector' ) );
            }
            if ( ! empty( $data['next_payment']['amount'] ) && ! empty( $data['next_payment']['on'] ) ) {
                $cards[] = array( 'ar-tax', self::money( $data['next_payment']['amount'] ),
                    /* translators: %s: date. */
                    sprintf( __( 'For the tax office or ZUS by %s (estimate)', 'agentready-connector' ), wp_date( get_option( 'date_format', 'Y-m-d' ), (int) strtotime( $data['next_payment']['on'] . ' 12:00 UTC' ) ) ) );
            }
        }
        echo '<div class="ar-cards">';
        foreach ( $cards as $card ) {
            echo '<div class="' . esc_attr( $card[0] ) . '"><b>' . esc_html( $card[1] ) . '</b><span>' . esc_html( $card[2] ) . '</span></div>';
        }
        echo '</div>';
    }

    private static function sharing( array $settings ): void {
        echo '<h2>' . esc_html__( 'What AgentReady receives', 'agentready-connector' ) . '</h2>';
        if ( ! self::destination() ) {
            echo '<p>' . esc_html__( 'Not set up yet. In AgentReady open Settings, Shop connection, and create a code. Then disconnect here and paste it.', 'agentready-connector' ) . '</p>';
            return;
        }
        echo '<p>' . esc_html__( 'Destination', 'agentready-connector' ) . ' <code>' . esc_html( self::destination() ) . '</code></p>';
        $reasons = array(
            'price' => __( 'no price', 'agentready-connector' ), 'duplicate' => __( 'SKU used twice', 'agentready-connector' ),
        );
        $parts = array(
            'catalog' => array( __( 'Products, once a day', 'agentready-connector' ), __( 'SKU, product name, net price and stock.', 'agentready-connector' ),
                __( 'Send products daily', 'agentready-connector' ), __( 'Stop sending products', 'agentready-connector' ) ),
            'orders'  => array( __( 'Sales, once an hour', 'agentready-connector' ),
                __( 'Order number, date, status, products, quantities, net amounts, cost, shipping, total and refunds of the last 13 months. AgentReady keeps them for 25 months.', 'agentready-connector' ),
                __( 'Send sales hourly', 'agentready-connector' ), __( 'Stop and delete sent sales', 'agentready-connector' ) ),
        );
        $any = false;
        foreach ( $parts as $part => $text ) {
            $on    = ! empty( $settings[ $part ] );
            $any   = $any || $on;
            $state = get_option( 'orders' === $part ? self::ORDERS : self::STATE, array() );
            echo '<h3>' . esc_html( $text[0] ) . '</h3><p>' . esc_html( $text[1] ) . '</p>';
            if ( $on && $settings[ $part ] !== self::destination() ) {
                echo '<p><strong>' . esc_html__( 'The destination changed. Stop and allow sending again.', 'agentready-connector' ) . '</strong></p>';
            } elseif ( $on ) {
                if ( 'catalog' === $part ) {
                    $line = ! empty( $state['done'] ) && wp_date( 'Y-m-d' ) === $state['day']
                        /* translators: %d: number of products. */
                        ? sprintf( __( 'Sent today: %d products.', 'agentready-connector' ), $state['sent'] ?? 0 )
                        : __( 'Not sent today yet.', 'agentready-connector' );
                } else {
                    $line = empty( $state['at'] ) ? __( 'Not sent yet.', 'agentready-connector' )
                        /* translators: 1: number of orders, 2: date and time. */
                        : sprintf( __( 'Sent so far: %1$d order updates. Last run %2$s.', 'agentready-connector' ), $state['sent'], wp_date( 'Y-m-d H:i', $state['at'] ) );
                }
                echo '<p><strong>' . esc_html( $line ) . '</strong> ' . esc_html( self::problem( $state['error'] ?? '' ) ) . '</p>';
                if ( 'catalog' === $part && ! empty( $state['skipped_count'] ) ) {
                    /* translators: 1: number of products, 2: largest number of products that can be sent. */
                    echo '<p>' . esc_html( sprintf( __( 'Left out: %1$d products without a usable price or above the limit of %2$d. The others were sent.', 'agentready-connector' ), $state['skipped_count'], self::PRODUCT_LIMIT ) ) . '</p><ul class="ul-disc">';
                    foreach ( $state['skipped'] as $id => $reason ) {
                        if ( ! get_post( $id ) ) {
                            continue;
                        }
                        echo '<li><a href="' . esc_url( (string) get_edit_post_link( $id ) ) . '">' . esc_html( get_the_title( $id ) ) . '</a> · ' . esc_html( $reasons[ $reason ] ?? $reason ) . '</li>';
                    }
                    echo '</ul>';
                }
                if ( 'orders' === $part && ! empty( $state['refused'] ) ) {
                    echo '<p>' . esc_html__( 'Orders that could not be used', 'agentready-connector' ) . ' ' . esc_html( implode( ', ', $state['refused'] ) ) . '</p>';
                }
            }
            self::form( ( $on ? 'disable_' : 'enable_' ) . $part );
            submit_button( $on ? $text[3] : $text[2], $on ? 'secondary' : 'primary', 'submit', false );
            echo '</form>';
        }
        if ( $any ) {
            echo '<p></p>';
            self::form( 'send_now' );
            submit_button( __( 'Send now', 'agentready-connector' ), 'secondary', 'submit', false );
            echo '</form>';
        }
    }

    public static function screen(): void {
        if ( ! current_user_can( 'manage_woocommerce' ) ) {
            wp_die( esc_html__( 'Access denied.', 'agentready-connector' ) );
        }
        $settings = get_option( self::OPTION, array() );
        echo '<div class="wrap"><h1>' . esc_html__( 'AgentReady', 'agentready-connector' ) . '</h1>';
        if ( self::connected() ) {
            $connection = 'connection' === sanitize_key( wp_unslash( $_GET['tab'] ?? '' ) ); // phpcs:ignore WordPress.Security.NonceVerification -- only chooses what is shown.
            echo '<nav class="nav-tab-wrapper">';
            foreach ( array( '' => __( 'Summary', 'agentready-connector' ), 'connection' => __( 'Connection', 'agentready-connector' ) ) as $tab => $label ) {
                echo '<a class="nav-tab' . ( $connection === ( '' !== $tab ) ? ' nav-tab-active' : '' ) . '" href="' . esc_url( admin_url( 'admin.php?page=' . self::PAGE . ( $tab ? '&tab=' . $tab : '' ) ) ) . '">' . esc_html( $label ) . '</a>';
            }
            echo '</nav><br>';
            if ( ! $connection ) {
                self::notice();
                self::overview( $settings );
                echo '</div>';
                return;
            }
        }
        echo '<p>' . esc_html__( 'Nothing leaves this shop until you allow it below. Customer names, addresses, e-mails and notes are never sent.', 'agentready-connector' ) . '</p>';
        self::notice();
        if ( ! self::connected() && self::can_read() ) {
            echo '<div class="card"><h2>' . esc_html__( 'Connect this shop', 'agentready-connector' ) . '</h2>';
            self::form( 'use_code' );
            echo '<p><label for="ar-code"><strong>' . esc_html__( 'Paste the code from AgentReady', 'agentready-connector' ) . '</strong></label></p>';
            echo '<p><textarea id="ar-code" name="code" rows="4" class="large-text code" required spellcheck="false" placeholder="AR1-…"></textarea></p>';
            echo '<p><label><input required type="checkbox" name="agree"> ' . esc_html__( 'Send products (SKU, name, net price, stock) and sales (order number, date, products, amounts, refunds) of this shop to AgentReady. No names, addresses, e-mails or notes of customers.', 'agentready-connector' ) . '</label></p>';
            submit_button( __( 'Connect', 'agentready-connector' ) );
            echo '</form></div>';
        }
        if ( ! self::connected() ) {
            if ( self::can_read() && self::destination() ) {
                echo '<h2>' . esc_html__( 'Or use the settings of wp-config.php', 'agentready-connector' ) . '</h2>';
                self::form( 'connect' );
                $currency = get_woocommerce_currency();
                ?>
                <p><label><input required type="checkbox" name="currency" value="<?php echo esc_attr( $currency ); ?>">
                <?php echo esc_html__( 'Confirm store currency', 'agentready-connector' ) . ' · ' . esc_html( $currency ); ?></label></p>
                <p><label><?php esc_html_e( 'Cost source', 'agentready-connector' ); ?>
                <select required name="cost">
                    <option value=""><?php esc_html_e( 'Choose a source', 'agentready-connector' ); ?></option>
                    <option value="missing"><?php esc_html_e( 'Unavailable or external', 'agentready-connector' ); ?></option>
                    <option value="cogs"><?php esc_html_e( 'WooCommerce cost of goods', 'agentready-connector' ); ?></option>
                </select></label></p>
                <p><label><?php esc_html_e( 'Pricing plugin (enter None if absent)', 'agentready-connector' ); ?>
                <input required name="pricing" maxlength="160" value="<?php echo esc_attr( $settings['pricing'] ?? '' ); ?>"></label></p>
                <?php
                submit_button( $settings ? __( 'Reconnect', 'agentready-connector' ) : __( 'Connect read-only', 'agentready-connector' ) );
                echo '</form>';
            } elseif ( ! self::can_read() ) {
                echo '<p>' . esc_html__( 'Missing order read permission. Sales preview is unavailable.', 'agentready-connector' ) . '</p>';
            }
            if ( $settings ) {
                self::form( 'erase' );
                echo '<label><input required type="checkbox" name="confirm_erase"> ' . esc_html__( 'Remove saved connector preferences only', 'agentready-connector' ) . '</label>';
                submit_button( __( 'Erase local preferences', 'agentready-connector' ), 'secondary' );
                echo '</form>';
            }
        } else {
            if ( get_current_user_id() === $settings['owner'] ) {
                self::sharing( $settings );
            }
            self::form( 'disconnect' );
            submit_button( __( 'Disconnect', 'agentready-connector' ), 'secondary' );
            echo '</form>';
            echo '<h2>' . esc_html__( 'Latest 10 sales in this shop', 'agentready-connector' ) . '</h2>';
            echo '<p>' . esc_html__( 'Line amounts exclude tax. Count the gross order refund once per order. A missing cost needs checking before a profit report.', 'agentready-connector' ) . '</p>';
            $rows = self::preview();
            if ( is_wp_error( $rows ) ) {
                echo '<p>' . esc_html( $rows->get_error_message() ) . '</p>';
            } elseif ( ! $rows ) {
                echo '<p>' . esc_html__( 'No order lines found.', 'agentready-connector' ) . '</p>';
            } else {
                echo '<table class="widefat striped"><thead><tr>';
                $columns = array(
                    'order_id' => __( 'Order ID', 'agentready-connector' ),
                    'status' => __( 'Status', 'agentready-connector' ),
                    'quantity' => __( 'Quantity', 'agentready-connector' ),
                    'line_cost' => __( 'Line cost', 'agentready-connector' ),
                    'line_refund' => __( 'Line refund (net)', 'agentready-connector' ),
                    'order_refund' => __( 'Order refund (gross)', 'agentready-connector' ),
                    'sku' => __( 'SKU', 'agentready-connector' ), 'variation' => __( 'Variation', 'agentready-connector' ),
                    'line' => __( 'Line', 'agentready-connector' ), 'amount' => __( 'Amount', 'agentready-connector' ),
                    'currency' => __( 'Currency', 'agentready-connector' ), 'date' => __( 'Date', 'agentready-connector' ) );
                foreach ( $columns as $label ) {
                    echo '<th scope="col">' . esc_html( $label ) . '</th>';
                }
                echo '</tr></thead><tbody>';
                foreach ( $rows as $row ) {
                    echo '<tr>';
                    foreach ( array_keys( $columns ) as $key ) {
                        echo '<td>' . esc_html( $row[ $key ] ?? '—' ) . '</td>';
                    }
                    echo '</tr>';
                }
                echo '</tbody></table>';
                if ( in_array( '', array_column( $rows, 'sku' ), true ) ) {
                    echo '<p>' . esc_html__( 'Missing SKU. Product-level matching is incomplete.', 'agentready-connector' ) . '</p>';
                }
            }
        }
        echo '</div>';
    }
}

add_action( 'agentready_connector_sync', array( AgentReady_Connector::class, 'sync' ) );
add_action( 'init', static fn() => load_plugin_textdomain( 'agentready-connector', false, dirname( plugin_basename( __FILE__ ) ) . '/languages' ) );
add_action( 'admin_menu', array( AgentReady_Connector::class, 'menu' ), 99 );
add_action( 'admin_post_agentready_connector_update', array( AgentReady_Connector::class, 'submit' ) );
register_deactivation_hook( __FILE__, array( AgentReady_Connector::class, 'disconnect' ) );
// Orders are read only through WooCommerce, so the plugin works with both ways in which WooCommerce stores them.
add_action( 'before_woocommerce_init', static function () {
    if ( class_exists( '\\Automattic\\WooCommerce\\Utilities\\FeaturesUtil' ) ) {
        \Automattic\WooCommerce\Utilities\FeaturesUtil::declare_compatibility( 'custom_order_tables', __FILE__, true );
        \Automattic\WooCommerce\Utilities\FeaturesUtil::declare_compatibility( 'cart_checkout_blocks', __FILE__, true );
    }
} );

if ( defined( 'WP_CLI' ) && WP_CLI ) {
    WP_CLI::add_command( 'agentready preview', static function () {
        $rows = AgentReady_Connector::preview();
        if ( is_wp_error( $rows ) ) {
            WP_CLI::error( $rows->get_error_message() );
        }
        WP_CLI::line( wp_json_encode( $rows, JSON_THROW_ON_ERROR ) );
    } );
}
