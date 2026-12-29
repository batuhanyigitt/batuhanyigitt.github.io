<?php
/**
 * Plugin Name: Test orders of the example shop (never use it in a real shop)
 * Description: Makes invented orders: many of today, or months of past sales with 30 to 100 orders each.
 */

defined( 'ABSPATH' ) || exit;

if ( 'local' !== wp_get_environment_type() ) {
    return;
}

/** One paid order, like the checkout makes it. */
function agentready_shop_order( array $items, array $person, array $more = array() ): WC_Order {
    $order = new WC_Order();
    foreach ( array( 'billing' => $person, 'shipping' => $more['to'] ?? $person ) as $kind => $who ) {
        $order->{"set_{$kind}_first_name"}( $who[0] );
        $order->{"set_{$kind}_last_name"}( $who[1] );
        $order->{"set_{$kind}_address_1"}( $who[2] );
        $order->{"set_{$kind}_city"}( $who[3] );
        $order->{"set_{$kind}_postcode"}( $who[4] );
        $order->{"set_{$kind}_country"}( $who[5] ?? 'PL' );
    }
    $order->set_billing_email( sanitize_title( $person[0] . '.' . $person[1] ) . '@example.com' );
    $order->set_customer_note( $more['note'] ?? '' );
    $order->set_payment_method( 'cod' );
    $order->set_payment_method_title( 'Cash on delivery' );
    $order->set_currency( 'PLN' );
    if ( isset( $more['at'] ) ) {
        $order->set_date_created( $more['at'] );
    }
    $furniture = false;
    $worth     = 0;
    foreach ( $items as $sku => $quantity ) {
        $product = wc_get_product( wc_get_product_id_by_sku( $sku ) );
        $order->add_product( $product, $quantity );
        $furniture = $furniture || 'furniture' === $product->get_shipping_class();
        $worth    += $quantity * $product->get_price();
    }
    $delivery = new WC_Order_Item_Shipping();
    $delivery->set_method_title( $furniture ? 'Furniture delivery' : 'Parcel' );
    $delivery->set_method_id( 'flat_rate' );
    $delivery->set_total( (string) round( ( $furniture ? 99 : ( $worth >= 199 ? 0 : 14.99 ) ) / 1.23, 2 ) );
    $order->add_item( $delivery );
    if ( ! empty( $more['coupon'] ) ) {
        $order->save();
        $order->apply_coupon( $more['coupon'] );
    } else {
        $order->calculate_totals();
    }
    $order->set_status( $more['status'] ?? 'processing' );
    if ( isset( $more['at'] ) && 'completed' === $order->get_status() ) {
        $order->set_date_paid( $more['at'] );
        $order->set_date_completed( $more['at'] + DAY_IN_SECONDS );
    }
    $order->save();
    return $order;
}

final class AgentReady_Test_Orders {
    public const LEAST = 30;
    public const MOST  = 100;
    /** Sales of each month next to a usual one, January first: a weak summer and a strong end of the year. */
    private const SEASON  = array( 0.72, 0.72, 0.85, 0.9, 0.95, 0.8, 0.7, 0.78, 0.95, 1.05, 1.35, 1.5 );
    private const HOURS   = array( 1, 1, 0, 0, 0, 1, 2, 4, 6, 7, 8, 8, 8, 7, 7, 8, 9, 10, 12, 14, 15, 13, 8, 3 );
    private const COUPON  = 'welcome10';
    /** How often, and what is in the basket. The shop lives from coffee. */
    private const BASKETS = array(
        array( 18, array( 'COF-BNS-250' => 1 ) ), array( 14, array( 'COF-BNS-250' => 2 ) ), array( 9, array( 'COF-BNS-250' => 1, 'MUG-CER-01' => 1 ) ),
        array( 6, array( 'COF-BNS-250' => 3, 'TEA-GRN-100' => 1 ) ), array( 8, array( 'MUG-CER-01' => 2 ) ), array( 6, array( 'MUG-CER-01' => 4, 'TEA-GRN-100' => 1 ) ),
        array( 9, array( 'TEA-GRN-100' => 2 ) ), array( 6, array( 'KTL-STL-1L' => 1 ) ), array( 4, array( 'KTL-STL-1L' => 1, 'TEA-GRN-100' => 1 ) ),
        array( 4, array( 'CSH-LIN-01' => 2 ) ), array( 4, array( 'CSH-LIN-01' => 1 ) ), array( 5, array( 'CDL-WAX-01' => 3 ) ),
        array( 4, array( 'CDL-WAX-01' => 1, 'MUG-CER-01' => 1 ) ), array( 4, array( 'LMP-BRS-01' => 1 ) ), array( 2, array( 'CHR-OAK-01' => 1 ) ), array( 1, array( 'CHR-OAK-01' => 2 ) ),
    );
    private const PEOPLE = array(
        array( 'Anna', 'Nowak', 'Lipowa 3', 'Kraków', '30-001' ), array( 'Piotr', 'Zieliński', 'Polna 18', 'Gdańsk', '80-001' ), array( 'Maria', 'Wójcik', 'Kwiatowa 7', 'Wrocław', '50-001' ),
        array( 'Jan', 'Kowalski', 'Długa 41', 'Warszawa', '00-001' ), array( 'Ewa', 'Lis', 'Słoneczna 5', 'Łódź', '90-001' ), array( 'Tomasz', 'Mazur', 'Ogrodowa 12', 'Poznań', '60-101' ),
        array( 'Agnieszka', 'Krawczyk', 'Szkolna 9', 'Lublin', '20-001' ), array( 'Marek', 'Dudek', 'Leśna 22', 'Katowice', '40-001' ), array( 'Kasia', 'Maj', 'Leśna 8', 'Poznań', '60-101' ),
        array( 'Michał', 'Wrona', 'Morska 4', 'Gdynia', '81-001' ), array( 'Zofia', 'Pawlak', 'Zielona 30', 'Szczecin', '70-001' ), array( 'Adam', 'Sikora', 'Górna 2', 'Rzeszów', '35-001' ),
        array( 'Julia', 'Król', 'Rynek 6', 'Toruń', '87-100' ), array( 'Paweł', 'Duda', 'Mickiewicza 15', 'Białystok', '15-001' ), array( 'Magda', 'Sowa', 'Parkowa 11', 'Opole', '45-001' ),
    );

    /** While old sales are made, no message leaves the shop for each of them and the stock stays. */
    private static bool $quiet = false;

    public static function quiet(): bool {
        return self::$quiet;
    }

    /** Orders the month should have: between 30 and 100, and the same number every time. */
    public static function target( DateTimeImmutable $first, int $ago ): int {
        $chance = 0.92 + ( crc32( $first->format( 'Y-m' ) ) % 17 ) / 100;
        $orders = 66 * self::SEASON[ (int) $first->format( 'n' ) - 1 ] * ( 1 - 0.022 * $ago ) * $chance;
        return max( self::LEAST, min( self::MOST, (int) round( $orders ) ) );
    }

    /** Every month from `$months` full months ago until now: the orders it has, and the orders it should have. */
    public static function months( int $months ): array {
        $now  = current_datetime();
        $this_month = $now->modify( 'first day of this month' )->setTime( 0, 0 );
        $rows = array();
        for ( $ago = $months; $ago >= 0; $ago-- ) {
            $first = $this_month->modify( "-$ago months" );
            $end   = min( $first->modify( '+1 month' ), $now->setTime( 0, 0 ) );
            $have  = count( wc_get_orders( array(
                'type' => 'shop_order', 'status' => array( 'processing', 'completed', 'on-hold', 'refunded' ), 'limit' => -1, 'return' => 'ids',
                'date_created' => $first->getTimestamp() . '...' . ( $first->modify( '+1 month' )->getTimestamp() - 1 ),
            ) ) );
            $share = max( 0, $end->getTimestamp() - $first->getTimestamp() ) / ( $first->modify( '+1 month' )->getTimestamp() - $first->getTimestamp() );
            $rows[] = array( 'first' => $first, 'end' => $end, 'have' => $have, 'missing' => max( 0, (int) round( self::target( $first, $ago ) * $share ) - $have ) );
        }
        return $rows;
    }

    private static function pick( array $weights ): int {
        $at = mt_rand( 1, array_sum( $weights ) );
        foreach ( $weights as $index => $weight ) {
            $at -= $weight;
            if ( $at <= 0 ) {
                return $index;
            }
        }
        return array_key_last( $weights );
    }

    private static function basket(): array {
        return self::BASKETS[ self::pick( array_column( self::BASKETS, 0 ) ) ][1];
    }

    private static function coupon(): string {
        if ( ! wc_get_coupon_id_by_code( self::COUPON ) ) {
            $coupon = new WC_Coupon();
            $coupon->set_code( self::COUPON );
            $coupon->set_discount_type( 'percent' );
            $coupon->set_amount( 10 );
            $coupon->save();
        }
        return self::COUPON;
    }

    /** Fills past months for at most `$seconds`. Returns how many orders are still missing. */
    public static function fill( int $months, float $seconds ): int {
        self::$quiet = true;
        $stop = microtime( true ) + $seconds;
        $left = 0;
        foreach ( self::months( $months ) as $month ) {
            $times = array();
            $days  = max( 1, (int) round( ( $month['end']->getTimestamp() - $month['first']->getTimestamp() ) / DAY_IN_SECONDS ) );
            for ( $i = 0; $i < $month['missing']; $i++ ) {
                $times[] = $month['first']->modify( '+' . mt_rand( 0, $days - 1 ) . ' days' )->setTime( self::pick( self::HOURS ), mt_rand( 0, 59 ), mt_rand( 0, 59 ) )->getTimestamp();
            }
            sort( $times );
            foreach ( $times as $at ) {
                if ( microtime( true ) > $stop ) {
                    ++$left;
                    continue;
                }
                $order = agentready_shop_order( self::basket(), self::PEOPLE[ array_rand( self::PEOPLE ) ], array(
                    'at' => $at, 'status' => $at < time() - 2 * DAY_IN_SECONDS ? 'completed' : 'processing', 'coupon' => mt_rand( 1, 100 ) <= 8 ? self::coupon() : '',
                ) );
                if ( mt_rand( 1, 100 ) <= 4 && $at < time() - 9 * DAY_IN_SECONDS ) {
                    self::give_back( $order, $at + mt_rand( 3, 8 ) * DAY_IN_SECONDS );
                }
            }
        }
        self::$quiet = false;
        return $left;
    }

    private static function give_back( WC_Order $order, int $at ): void {
        $line = current( $order->get_items() );
        $tax  = array_map( static fn( $amount ) => (float) $amount, $line->get_taxes()['total'] );
        $done = wc_create_refund( array(
            'order_id' => $order->get_id(), 'amount' => wc_format_decimal( $line->get_total() + array_sum( $tax ), 2 ), 'reason' => 'Returned',
            'line_items' => array( $line->get_id() => array( 'qty' => $line->get_quantity(), 'refund_total' => $line->get_total(), 'refund_tax' => $tax ) ),
        ) );
        if ( ! is_wp_error( $done ) ) {
            $done->set_date_created( $at );
            $done->save();
        }
    }

    /** Orders of today, as if visitors had bought just now. About one in twelve needs a person. */
    public static function today( int $count, float $seconds ): int {
        $stop     = microtime( true ) + $seconds;
        $midnight = current_datetime()->setTime( 0, 0 )->getTimestamp();
        $unusual  = array(
            array( array( 'TBL-OAK-180' => 1 ), array() ),
            array( array( 'CHR-OAK-01' => 4 ), array() ),
            array( array( 'COF-BNS-250' => 12 ), array( 'note' => 'Coffee for our office. Please add an invoice.' ) ),
            array( array( 'KTL-STL-1L' => 1 ), array( 'to' => array( 'Ola', 'Wójcik', 'Lindenstr. 14', 'Berlin', '10969', 'DE' ), 'note' => 'A birthday present for my sister in Berlin.' ) ),
            array( array( 'LMP-BRS-01' => 2 ), array( 'to' => array( 'T.', 'Berg', 'Hauptstr. 9', 'Hamburg', '20095', 'DE' ) ) ),
        );
        while ( $count > 0 && microtime( true ) < $stop ) {
            list( $items, $more ) = 1 === mt_rand( 1, 12 ) ? $unusual[ array_rand( $unusual ) ] : array( self::basket(), array() );
            foreach ( $items as $sku => $quantity ) { // sold out: the supplier brings new goods
                $product = wc_get_product( wc_get_product_id_by_sku( $sku ) );
                if ( $product->get_stock_quantity() < $quantity ) {
                    wc_update_product_stock( $product, 40, 'increase' );
                }
            }
            agentready_shop_order( $items, self::PEOPLE[ array_rand( self::PEOPLE ) ], $more + array( 'at' => max( $midnight, time() - 240 * $count + mt_rand( 0, 200 ) ) ) );
            --$count;
        }
        return $count;
    }

    /** Sends the sales to the panel. `left` is 1 while there is more to send, `problem` says why it stopped. */
    public static function send(): array {
        wp_clear_scheduled_hook( 'agentready_connector_sync', array( 'more' ) );
        do_action( 'agentready_connector_sync' );
        $state = get_option( 'agentready_connector_order_state', array() );
        return array(
            'left'    => wp_next_scheduled( 'agentready_connector_sync', array( 'more' ) ) ? 1 : 0,
            'problem' => $state ? (string) $state['error'] : 'not connected',
        );
    }

    public static function answer(): void {
        check_ajax_referer( 'agentready_test_orders' );
        if ( ! current_user_can( 'manage_woocommerce' ) ) {
            wp_send_json_error( null, 403 );
        }
        $number = max( 0, min( 500, absint( $_POST['number'] ?? 0 ) ) );
        switch ( sanitize_key( $_POST['step'] ?? '' ) ) {
            case 'count':
                wp_send_json_success( array( 'left' => array_sum( array_column( self::months( min( 12, $number ) ), 'missing' ) ) ) );
                break;
            case 'past':
                wp_send_json_success( array( 'left' => self::fill( min( 12, $number ), 5 ) ) );
                break;
            case 'today':
                wp_send_json_success( array( 'left' => self::today( $number, 5 ) ) );
                break;
            case 'send':
                wp_send_json_success( self::send() );
        }
        wp_send_json_error( null, 400 );
    }

    public static function menu(): void {
        add_menu_page( 'Test orders', 'Test orders', 'manage_woocommerce', 'test-orders', array( self::class, 'screen' ), 'dashicons-cart', 54 );
    }

    public static function screen(): void {
        $panel = defined( 'COMMERCEFLOW_DASHBOARD_URL' ) ? COMMERCEFLOW_DASHBOARD_URL : 'http://localhost:3000';
        ?>
        <div class="wrap" id="test-orders" style="max-width:760px">
            <h1>Test orders</h1>
            <p>Invented orders for trying out AgentReady. Nobody pays, nothing is delivered and no e-mail leaves.</p>
            <div class="card" style="max-width:none"><h2>1. Orders of today</h2>
                <p>Like visitors who have just bought something. A few are unusual, so they wait for you in the review queue.</p>
                <p><label>How many? <input type="number" id="many" min="1" max="500" value="100" style="width:80px"></label>
                    <button class="button button-primary" data-step="today">Make the orders</button></p></div>
            <div class="card" style="max-width:none"><h2>2. Past sales</h2>
                <p>Between <?php echo esc_html( self::LEAST . ' and ' . self::MOST ); ?> orders a month, fewer in summer and more before Christmas. Months that already have orders are only filled up.</p>
                <p><?php foreach ( array( 1 => '1 month', 3 => '3 months', 6 => '6 months', 9 => '9 months', 12 => '1 year' ) as $number => $label ) : ?>
                    <button class="button" data-step="past" data-number="<?php echo esc_attr( $number ); ?>"><?php echo esc_html( $label ); ?></button>
                <?php endforeach; ?></p></div>
            <div id="work" class="card" style="max-width:none" hidden aria-live="polite"><h2 id="say"></h2><progress id="bar" style="width:100%"></progress>
                <p id="next" hidden>Look at them in the panel:
                    <a target="_blank" href="<?php echo esc_url( "$panel/profit/months" ); ?>">Months and forecast</a> ·
                    <a target="_blank" href="<?php echo esc_url( "$panel/reviews" ); ?>">Review queue</a> ·
                    <a target="_blank" href="<?php echo esc_url( "$panel/orders" ); ?>">Orders</a> (choose the store Oakline Home)</p></div>
            <h2>Orders in this shop</h2>
            <table id="counts" class="widefat striped" style="max-width:360px"><thead><tr><th>Month</th><th style="text-align:right">Orders</th></tr></thead><tbody>
            <?php foreach ( array_reverse( self::months( 12 ) ) as $row ) : ?>
                <tr><td><?php echo esc_html( wp_date( 'F Y', $row['first']->getTimestamp() ) ); ?></td><td style="text-align:right"><?php echo esc_html( $row['have'] ); ?></td></tr>
            <?php endforeach; ?></tbody></table>
        </div>
        <script>
        ( () => {
            const get = id => document.getElementById( id );
            const buttons = document.querySelectorAll( '#test-orders button' );
            const ask = async ( step, number ) => {
                const body = new URLSearchParams( { action: 'agentready_test_orders', _ajax_nonce: <?php echo wp_json_encode( wp_create_nonce( 'agentready_test_orders' ) ); ?>, step, number } );
                const answer = await fetch( ajaxurl, { method: 'POST', body } );
                if ( ! answer.ok ) throw new Error( answer.status );
                const { left, problem } = ( await answer.json() ).data;
                if ( problem ) throw new Error( `the panel did not answer: ${ problem }` );
                return left;
            };
            buttons.forEach( button => button.addEventListener( 'click', async () => {
                const step = button.dataset.step;
                const number = Number( button.dataset.number || get( 'many' ).value );
                buttons.forEach( item => { item.disabled = true; } );
                get( 'work' ).hidden = false;
                get( 'next' ).hidden = true;
                get( 'work' ).scrollIntoView( { block: 'nearest' } );
                try {
                    const all = step === 'today' ? number : await ask( 'count', number );
                    let left = all;
                    get( 'bar' ).max = all || 1;
                    while ( left > 0 ) {
                        get( 'bar' ).value = all - left;
                        get( 'say' ).textContent = `Making orders: ${ all - left } of ${ all }`;
                        left = await ask( step, step === 'today' ? left : number );
                    }
                    get( 'say' ).textContent = 'Sending the sales to AgentReady…';
                    get( 'bar' ).removeAttribute( 'value' );
                    while ( await ask( 'send', 0 ) ) { /* more to send */ }
                    get( 'bar' ).value = get( 'bar' ).max;
                    get( 'say' ).textContent = all ? `Done: ${ all } new orders` : 'These months are full already. Nothing was added.';
                    get( 'next' ).hidden = false;
                    const page = new DOMParser().parseFromString( await ( await fetch( location.href ) ).text(), 'text/html' );
                    get( 'counts' ).replaceWith( page.getElementById( 'counts' ) );
                } catch ( error ) {
                    get( 'say' ).textContent = `It stopped (${ error.message }). Press the button again: it goes on where it was.`;
                }
                buttons.forEach( item => { item.disabled = false; } );
            } ) );
        } )();
        </script>
        <?php
    }
}

add_action( 'admin_menu', array( 'AgentReady_Test_Orders', 'menu' ) );
add_action( 'wp_ajax_agentready_test_orders', array( 'AgentReady_Test_Orders', 'answer' ) );
add_filter( 'woocommerce_webhook_should_deliver', static fn( $yes ) => $yes && ! AgentReady_Test_Orders::quiet() );
add_filter( 'woocommerce_can_reduce_order_stock', static fn( $yes ) => $yes && ! AgentReady_Test_Orders::quiet() );
