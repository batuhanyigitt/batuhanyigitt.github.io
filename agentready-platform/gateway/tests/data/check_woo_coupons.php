<?php
/**
 * Replays the recorded carts in a throwaway WooCommerce store and lists every difference.
 * Run it before trusting a newer WooCommerce version:
 *   wp eval-file gateway/tests/data/check_woo_coupons.php
 * Add "save" to write the new results back. NEVER run this on a live shop: it edits products, coupons and tax settings.
 */
defined( 'ABSPATH' ) || exit;

$file    = __DIR__ . '/woocommerce_11_4_coupons.json';
$file    = is_file( $file ) ? $file : getcwd() . '/gateway/tests/data/woocommerce_11_4_coupons.json';
$carts   = json_decode( file_get_contents( $file ), true );
$options = array( 'calc_taxes', 'prices_include_tax', 'tax_display_cart', 'default_country', 'tax_based_on', 'calc_discounts_sequentially' );
$before  = array();
foreach ( $options as $option ) {
	$before[ $option ] = get_option( 'woocommerce_' . $option );
}

$rate = WC_Tax::_insert_tax_rate(
	array(
		'tax_rate_country' => 'PL', 'tax_rate' => '23.0000', 'tax_rate_name' => 'VAT', 'tax_rate_priority' => 1,
		'tax_rate_compound' => 0, 'tax_rate_shipping' => 1, 'tax_rate_order' => 1, 'tax_rate_class' => '',
	)
);
WC_Cache_Helper::invalidate_cache_group( 'taxes' );
update_option( 'woocommerce_default_country', 'PL' );
update_option( 'woocommerce_tax_based_on', 'base' );
wc_load_cart();
wp_set_current_user( 1 );

$different = 0;
foreach ( $carts as $index => $row ) {
	$gross = $row['price_vat_bps'] > 0;
	update_option( 'woocommerce_calc_taxes', $gross ? 'yes' : 'no' );
	update_option( 'woocommerce_prices_include_tax', $gross ? 'yes' : 'no' );
	update_option( 'woocommerce_tax_display_cart', $row['display_vat_bps'] ? 'incl' : 'excl' );
	update_option( 'woocommerce_calc_discounts_sequentially', $row['sequential'] ? 'yes' : 'no' );

	$cart = WC()->cart;
	$cart->empty_cart();
	$cart->remove_coupons();
	wc_clear_notices();
	foreach ( $row['items'] as list( $sku, $price, $quantity ) ) {
		$product = wc_get_product( wc_get_product_id_by_sku( $sku ) ) ?: new WC_Product_Simple();
		$product->set_name( $sku );
		$product->set_sku( $sku );
		$product->set_regular_price( $price / 100 );
		$product->set_status( 'publish' );
		$cart->add_to_cart( $product->save(), $quantity );
	}
	foreach ( $row['coupons'] as list( $code, $type, $amount, $minimum, $excluded ) ) {
		$coupon = new WC_Coupon( wc_get_coupon_id_by_code( $code ) ?: 0 );
		$coupon->set_code( $code );
		$coupon->set_discount_type( $type );
		$coupon->set_amount( $amount );
		$coupon->set_minimum_amount( $minimum ?: '' );
		$coupon->set_excluded_product_ids( $excluded ? array( wc_get_product_id_by_sku( 'P0' ) ) : array() );
		$coupon->save();
	}
	$cart->calculate_totals();
	$rejected = array();
	foreach ( $row['coupons'] as list( $code ) ) {
		if ( ! $cart->apply_coupon( $code ) ) {
			$rejected[] = $code;
		}
	}
	$cart->calculate_totals();

	$lines = array();
	foreach ( $cart->get_cart() as $item ) {
		$lines[ $item['data']->get_sku() ] = (int) round( $item['line_total'] * 100 );
	}
	$shown = $cart->get_displayed_subtotal() - $cart->get_discount_total()
		- ( $cart->display_prices_including_tax() ? $cart->get_discount_tax() : 0 );
	$now   = array(
		'lines' => $lines, 'total' => (int) round( $cart->get_cart_contents_total() * 100 ),
		'shown' => (int) round( $shown * 100 ), 'rejected' => $rejected,
	);
	if ( array_intersect_key( $row, $now ) != $now ) { // phpcs:ignore -- order of lines does not matter.
		++$different;
		echo wp_json_encode( array( 'cart' => $index, 'recorded' => array_intersect_key( $row, $now ), 'now' => $now ) ), "\n";
	}
	$carts[ $index ] = array_merge( $row, $now );
}

$cart->empty_cart();
WC_Tax::_delete_tax_rate( $rate );
foreach ( $before as $option => $value ) {
	update_option( 'woocommerce_' . $option, $value );
}
if ( in_array( 'save', $args ?? array(), true ) ) {
	file_put_contents( $file, "[\n" . implode( ",\n", array_map( 'wp_json_encode', $carts ) ) . "\n]\n" );
}
printf( "WooCommerce %s: %d carts, %d different\n", WC()->version, count( $carts ), $different );
