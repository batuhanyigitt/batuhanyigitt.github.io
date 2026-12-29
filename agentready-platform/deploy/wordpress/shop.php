<?php
/**
 * Plugin Name: Example shop on this computer (never use it in a real shop)
 * Description: Lets the local example shop reach AgentReady inside Docker, keeps e-mails here and sends sales at once.
 */

defined( 'ABSPATH' ) || exit;

if ( 'local' !== wp_get_environment_type() ) {
    return;
}

/** WordPress refuses private addresses. Only the names of our own containers are allowed. */
function agentready_shop_hosts(): array {
    return array_filter( explode( ' ', (string) getenv( 'SHOP_HOSTS' ) ) );
}
add_filter( 'http_request_host_is_external', static fn( $external, $host ) => $external || in_array( $host, agentready_shop_hosts(), true ), 10, 2 );
add_filter( 'http_allowed_safe_ports', static fn( $ports ) => array_merge( $ports, array( 8001 ) ) );

/** The AgentReady address here has a certificate of this computer only. The plugin itself still insists on HTTPS. */
add_filter( 'http_request_args', static function ( $args, $url ) {
    if ( getenv( 'SHOP_CA' ) && wp_parse_url( $url, PHP_URL_HOST ) === wp_parse_url( (string) getenv( 'AR_CATALOG_URL' ), PHP_URL_HOST ) ) {
        $args['sslcertificates'] = getenv( 'SHOP_CA' );
    }
    return $args;
}, 10, 2 );

/** Inside the container the shop answers on port 80, not on the port of this computer. */
function agentready_shop_inside( string $url ): string {
    return getenv( 'SHOP_INSIDE' ) ? str_replace( home_url(), (string) getenv( 'SHOP_INSIDE' ), $url ) : $url;
}
add_filter( 'cron_request', static fn( $request ) => array_merge( $request, array( 'url' => agentready_shop_inside( $request['url'] ) ) ) );
add_filter( 'as_async_request_queue_runner_query_url', 'agentready_shop_inside' );

add_filter( 'pre_wp_mail', '__return_true' );
add_filter( 'woocommerce_email_actions', '__return_empty_array' );
add_filter( 'woocommerce_webhook_deliver_async', '__return_false' );
/** Sent at once means sent from the checkout, where WooCommerce leaves out the part that describes an order. */
add_filter( 'wc_rest_should_load_namespace', static fn( $load, $ns ) => $load || 'wc/v3/' === trailingslashit( $ns ), 10, 2 );

/** A real shop sends its sales once an hour. Here nobody wants to wait. */
add_action( 'woocommerce_order_status_changed', static function () {
    if ( ! AgentReady_Test_Orders::quiet() ) {
        wp_schedule_single_event( time(), 'agentready_connector_sync', array( 'order' ) );
    }
} );

/** As in the shop's own delivery page: free delivery is for parcels, not for furniture. */
add_filter( 'woocommerce_package_rates', static function ( $rates, $package ) {
    foreach ( $package['contents'] as $item ) {
        if ( 'furniture' === $item['data']->get_shipping_class() ) {
            return array_filter( $rates, static fn( $rate ) => 'free_shipping' !== $rate->get_method_id() );
        }
    }
    return $rates;
}, 10, 2 );
