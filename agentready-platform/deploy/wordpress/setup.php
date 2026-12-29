<?php
/**
 * Fills the local example shop: wp eval-file setup.php settings|products|connect|webhooks|live
 * Every step can run again and then changes nothing that is already there. Prints one line of JSON.
 */

defined( 'ABSPATH' ) || exit;
if ( ! defined( 'WP_CLI' ) || 'local' !== wp_get_environment_type() ) {
    exit( 1 );
}
wp_set_current_user( get_user_by( 'login', 'admin' )->ID );

/** Name, price with VAT, purchase price without VAT, stock, group. The prices fit the shop's documents in AgentReady. */
const SHOP_PRODUCTS = array(
    'MUG-CER-01'  => array( 'Ceramic Mug', 49, 17.5, 120, 'Kitchen', 'mug', 'A white mug with a lilac rim. 350 ml. Safe in the dishwasher.' ),
    'TEA-GRN-100' => array( 'Green Tea 100g', 39, 14, 80, 'Kitchen', 'tea', 'Loose green tea in a paper bag that closes again.' ),
    'COF-BNS-250' => array( 'Coffee Beans 250g', 45, 19, 60, 'Kitchen', 'coffee', 'Whole beans, medium roast. For filter and espresso.' ),
    'KTL-STL-1L'  => array( 'Steel Kettle 1L', 189, 96, 34, 'Kitchen', 'kettle', 'A steel kettle for every kind of stove.' ),
    'LMP-BRS-01'  => array( 'Brass Lamp', 449, 238, 12, 'Living room', 'lamp', 'A table lamp made of brass. It gets a patina over time.' ),
    'CSH-LIN-01'  => array( 'Linen Cushion', 89, 61, 40, 'Living room', 'cushion', 'A cushion made of washed linen, 45 by 45 cm.' ),
    'CDL-WAX-01'  => array( 'Beeswax Candle', 29, 9.5, 6, 'Living room', 'candle', 'Burns for about 40 hours.' ),
    'CHR-OAK-01'  => array( 'Oak Chair', 899, 512, 18, 'Furniture', 'chair', 'Solid oak, oiled. Comes ready to use.' ),
    'TBL-OAK-180' => array( 'Oak Dining Table', 3299, 1980, 14, 'Furniture', 'table', 'Solid oak, 180 by 90 cm, for six people.' ),
);

function shop_picture( string $name, string $title, int $parent ): int {
    $file   = ( getenv( 'SHOP_FILES' ) ?: '/opt/shop' ) . "/images/$name.png";
    $upload = wp_upload_bits( "$name.png", null, (string) file_get_contents( $file ) );
    if ( $upload['error'] ) {
        WP_CLI::error( 'Picture not saved: ' . $upload['error'] );
    }
    $id = wp_insert_attachment( array( 'post_mime_type' => 'image/png', 'post_title' => $title, 'post_status' => 'inherit' ), $upload['file'], $parent );
    require_once ABSPATH . 'wp-admin/includes/image.php';
    wp_update_attachment_metadata( $id, wp_generate_attachment_metadata( $id, $upload['file'] ) );
    return $id;
}

$out  = array();
$step = $args[0] ?? '';

if ( 'settings' === $step ) {
    foreach ( array(
        'woocommerce_currency' => 'PLN', 'woocommerce_default_country' => 'PL', 'woocommerce_store_address' => 'Dębowa 12',
        'woocommerce_store_city' => 'Poznań', 'woocommerce_store_postcode' => '61-001', 'woocommerce_price_decimal_sep' => ',',
        'woocommerce_price_thousand_sep' => ' ', 'woocommerce_currency_pos' => 'right_space', 'woocommerce_calc_taxes' => 'yes',
        'woocommerce_prices_include_tax' => 'yes', 'woocommerce_tax_display_shop' => 'incl', 'woocommerce_tax_display_cart' => 'incl',
        'woocommerce_coming_soon' => 'no', 'woocommerce_task_list_hidden' => 'yes', 'woocommerce_onboarding_profile' => array( 'skipped' => true ),
        'woocommerce_feature_cost_of_goods_sold_enabled' => 'yes', 'woocommerce_allow_tracking' => 'no',
        'woocommerce_cod_settings' => array( 'enabled' => 'yes', 'title' => 'Cash on delivery', 'description' => 'You pay the driver.', 'enable_for_virtual' => 'yes' ),
        'timezone_string' => 'Europe/Warsaw', 'blogname' => 'Oakline Home', 'blogdescription' => 'Example shop on this computer',
    ) as $name => $value ) {
        update_option( $name, $value );
    }
    // WordPress's own set-up page switches these rules off when it cannot reach itself. Without them the basket,
    // the checkout and every page except the first one answer 404.
    global $wp_rewrite;
    require_once ABSPATH . 'wp-admin/includes/misc.php';
    $wp_rewrite->init();
    if ( ! insert_with_markers( ABSPATH . '.htaccess', 'WordPress', explode( "\n", $wp_rewrite->mod_rewrite_rules() ) ) ) {
        WP_CLI::error( 'The address rules (.htaccess) could not be written.' );
    }
    WC_Install::create_pages();
    foreach ( array( 'sample-page' => 'page', 'hello-world' => 'post' ) as $slug => $type ) {
        $sample = get_page_by_path( $slug, OBJECT, $type );
        if ( $sample ) {
            wp_delete_post( $sample->ID, true );
        }
    }
    update_option( 'show_on_front', 'page' );
    update_option( 'page_on_front', wc_get_page_id( 'shop' ) );
    if ( ! WC_Tax::find_rates( array( 'country' => 'PL' ) ) ) {
        WC_Tax::_insert_tax_rate( array( 'tax_rate_country' => 'PL', 'tax_rate' => '23', 'tax_rate_name' => 'VAT', 'tax_rate_priority' => 1, 'tax_rate_shipping' => 1, 'tax_rate_class' => '' ) );
    }
    $out = array( 'currency' => get_woocommerce_currency() );
}

if ( 'products' === $step ) {
    $class = term_exists( 'furniture', 'product_shipping_class' ) ?: wp_insert_term( 'Furniture', 'product_shipping_class', array( 'slug' => 'furniture' ) );
    if ( ! WC_Shipping_Zones::get_zones() ) {
        foreach ( array( 'PL' => array( 'Poland', 14.99, 99, 199 ), 'DE' => array( 'Germany', 25, 210, 250 ) ) as $country => $price ) {
            $zone = new WC_Shipping_Zone();
            $zone->set_zone_name( $price[0] );
            $zone->add_location( $country, 'country' );
            $zone->save();
            $flat = $zone->add_shipping_method( 'flat_rate' );
            $net  = static fn( $gross ) => (string) round( $gross / 1.23, 2 );
            update_option( "woocommerce_flat_rate_{$flat}_settings", array( 'title' => 'Delivery', 'tax_status' => 'taxable', 'cost' => '0', 'type' => 'order', 'no_class_cost' => $net( $price[1] ), 'class_cost_' . $class['term_id'] => $net( $price[2] ) ) );
            $free = $zone->add_shipping_method( 'free_shipping' );
            update_option( "woocommerce_free_shipping_{$free}_settings", array( 'title' => 'Free delivery', 'requires' => 'min_amount', 'min_amount' => (string) $price[3] ) );
        }
    }
    foreach ( SHOP_PRODUCTS as $sku => list( $name, $price, $cost, $stock, $group, $picture, $text ) ) {
        if ( wc_get_product_id_by_sku( $sku ) ) {
            continue;
        }
        $category = term_exists( $group, 'product_cat' ) ?: wp_insert_term( $group, 'product_cat' );
        $product  = new WC_Product_Simple();
        $product->set_name( $name );
        $product->set_sku( $sku );
        $product->set_regular_price( (string) $price );
        $product->set_short_description( $text );
        $product->set_category_ids( array( (int) $category['term_id'] ) );
        $product->set_manage_stock( true );
        $product->set_stock_quantity( $stock );
        if ( is_callable( array( $product, 'set_cogs_value' ) ) ) {
            $product->set_cogs_value( (float) $cost );
        }
        if ( 'Furniture' === $group ) {
            $product->set_shipping_class_id( (int) $class['term_id'] );
        }
        $id = $product->save();
        $product->set_image_id( shop_picture( $picture, $name, $id ) );
        $product->save();
    }
    if ( ! get_option( 'agentready_shop_filled' ) ) {
        // The panel's own example orders have the numbers 1001 to 1040. Orders of this shop start above them.
        $GLOBALS['wpdb']->query( "ALTER TABLE {$GLOBALS['wpdb']->posts} AUTO_INCREMENT = 5001" ); // phpcs:ignore
        AgentReady_Test_Orders::fill( 1, 600 );
        update_option( 'agentready_shop_filled', 1, false );
    }
    $out = array( 'products' => count( wc_get_products( array( 'limit' => -1, 'return' => 'ids' ) ) ) );
}

if ( 'connect' === $step ) {
    $setup = get_option( 'agentready_connector_settings', array() );
    if ( empty( $setup['owner'] ) ) {
        AgentReady_Connector::configure( 'connect', array( 'currency' => 'PLN', 'cost' => 'cogs', 'pricing' => 'None' ) );
    }
    foreach ( array( 'catalog', 'orders' ) as $part ) {
        if ( empty( get_option( 'agentready_connector_settings' )[ $part ] ) ) {
            AgentReady_Connector::configure( "enable_$part", array() );
        }
    }
    AgentReady_Connector::configure( 'send_now', array() );
    $catalog = get_option( 'agentready_connector_catalog_state', array() );
    $orders  = get_option( 'agentready_connector_order_state', array() );
    $writer  = username_exists( 'commerceflow-notes' ) ?: wp_create_user( 'commerceflow-notes', wp_generate_password( 40 ), 'notes@oakline.example' );
    ( new WP_User( $writer ) )->set_role( 'commerceflow_note_writer' );
    WP_Application_Passwords::delete_all_application_passwords( $writer );
    list( $password ) = WP_Application_Passwords::create_new_application_password( $writer, array( 'name' => 'AgentReady' ) );
    $out = array(
        'products_sent' => ! empty( $catalog['done'] ), 'orders_sent' => (int) ( $orders['sent'] ?? 0 ),
        'problem' => (string) ( ( $catalog['error'] ?? '' ) ?: ( $orders['error'] ?? '' ) ), 'password' => $password,
    );
}

if ( 'webhooks' === $step ) {
    $address = (string) getenv( 'SHOP_WEBHOOK_URL' );
    $known   = array();
    foreach ( ( new WC_Webhook_Data_Store() )->get_webhooks_ids() as $id ) {
        $hook = new WC_Webhook( $id );
        $known[ $hook->get_topic() ] = $hook;
    }
    foreach ( array( 'order.created', 'order.updated' ) as $topic ) {
        $hook = $known[ $topic ] ?? new WC_Webhook();
        $hook->set_name( "AgentReady $topic" );
        $hook->set_user_id( get_current_user_id() );
        $hook->set_topic( $topic );
        $hook->set_secret( (string) getenv( 'SHOP_WEBHOOK_SECRET' ) );
        $hook->set_delivery_url( $address );
        $hook->set_api_version( 'wp_api_v3' );
        $hook->set_status( 'active' );
        $hook->save();
    }
    $out['webhooks'] = 2;
}

// WordPress loads webhooks when it starts, so the orders that they announce need a command of their own.
if ( 'live' === $step && ! get_option( 'agentready_shop_live' ) ) {
    update_option( 'agentready_shop_live', 1, false );
    $out['normal']  = agentready_shop_order( array( 'MUG-CER-01' => 2, 'TEA-GRN-100' => 1 ), array( 'Ewa', 'Lis', 'Słoneczna 5', 'Łódź', '90-001' ) )->get_id();
    $out['gift']    = agentready_shop_order( array( 'KTL-STL-1L' => 1 ), array( 'Maria', 'Wójcik', 'Kwiatowa 7', 'Wrocław', '50-001' ), array( 'to' => array( 'Ola', 'Wójcik', 'Lindenstr. 14', 'Berlin', '10969', 'DE' ), 'note' => 'This is a birthday present for my sister in Berlin.' ) )->get_id();
    $out['unusual'] = agentready_shop_order( array( 'TBL-OAK-180' => 1, 'CHR-OAK-01' => 2 ), array( 'Tomasz', 'Berg', 'Długa 9', 'Gdańsk', '80-001' ), array( 'to' => array( 'Tomasz', 'Berg', 'Hauptstr. 9', 'Hamburg', '20095', 'DE' ) ) )->get_id();
}

WP_CLI::line( 'RESULT ' . wp_json_encode( $out ) );
