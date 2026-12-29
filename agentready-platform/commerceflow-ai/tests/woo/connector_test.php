<?php
/** Runs the order part of the connector plugin without WordPress: small stand-ins for the functions that it calls. */

const ABSPATH = '/';
const DAY_IN_SECONDS = 86400;
const MINUTE_IN_SECONDS = 60;
const URL = 'https://panel.example/stores/7/insights/v1';
putenv('AR_CATALOG_URL=https://panel.example');
putenv('AR_CATALOG_STORE_ID=7');
putenv('AR_CATALOG_KEY=' . str_repeat('k', 43));

set_error_handler(function ($level, $text) { throw new ErrorException($text); });
$options = [];
$shop = [];
$panel = [];      // orders the panel holds
$online = true;
$planned = [];
$requests = 0;

function add_action(...$a) {}
function add_filter(...$a) {}
function register_deactivation_hook(...$a) {}
function get_option($name, $default = false) { global $options; return $options[$name] ?? $default; }
function delete_option($name) { global $options; unset($options[$name]); return true; }
function set_transient($name, $value, $seconds) { return update_option($name, $value); }
function current_user_can($cap) { return true; }
function get_current_user_id() { return 1; }
function get_transient($name) { return get_option($name); }
function delete_transient($name) { return delete_option($name); }
function wp_get_current_user() { return (object) ['ID' => 5, 'display_name' => 'Anna Nowak']; }
function wp_next_scheduled($hook) { return false; }
function wp_schedule_event($at, $every, $hook) { return true; }
function wp_unschedule_hook($hook) { return 0; }
function update_option($name, $value, $load = null) { global $options; $options[$name] = $value; return true; }
function wp_date($format) { return gmdate($format); }
function wp_json_encode($value, $flags = 0) { return json_encode($value, $flags); }
function wp_strip_all_tags($text) { return strip_tags($text); }
function absint($value) { return abs((int) $value); }
function user_can(...$a) { return true; }
function wc_get_order_statuses() { return ['wc-processing' => '', 'wc-completed' => '', 'wc-cancelled' => '']; }
function wp_schedule_single_event($at, $hook, $args) { global $planned; $planned[] = $args; return true; }
$currency = 'PLN';
function get_woocommerce_currency() { global $currency; return $currency; }
function wp_remote_retrieve_response_code($r) { return $r['code'] ?? ''; }
function wp_remote_retrieve_body($r) { return $r['body'] ?? ''; }
function wp_safe_remote_request($url, $args)
{
    global $panel, $online, $requests, $asked;
    $requests++;
    $asked = [$url, $args['headers']['X-AgentReady-Catalog']];
    if (!$online) {
        return [];  // like a WP_Error: no status and no body
    }
    if ($args['method'] === 'DELETE') {
        $panel = [];
        return ['code' => 200, 'body' => '{}'];
    }
    if (str_ends_with($url, '/summary') || str_ends_with($url, '/open')) {
        global $answer, $body;
        $body = $args['body'];
        return $answer;
    }
    $sent = json_decode($args['body'], true);
    foreach ($sent['orders'] as $order) {
        if ($order['lines'][0]['sku'] === 'BAD') {
            return ['code' => 422, 'body' => '{}'];
        }
    }
    foreach ($sent['orders'] as $order) {
        $panel[$order['order_id']] = $order;
    }
    foreach ($sent['removed'] as $id) {
        unset($panel[$id]);
    }
    return ['code' => 200, 'body' => json_encode(['orders' => count($sent['orders'])])];
}
function wc_get_products($args) { return []; }
function wc_get_orders($args)
{
    global $shop;
    $since = (int) substr($args['date_modified'], 2);
    $from = (int) substr($args['date_created'], 2);
    $found = array_filter($shop, fn ($order) => $order->modified >= $since && $order->created >= $from);
    usort($found, fn ($a, $b) => $a->modified <=> $b->modified);
    return array_slice($found, 0, $args['limit']);
}

class Moment
{
    public function __construct(private int $at) {}
    public function getTimestamp() { return $this->at; }
    public function date($format) { return gmdate($format, $this->at); }
}
class Item
{
    public function __construct(private string $sku) {}
    public function get_quantity() { return 1; }
    public function get_variation_id() { return 0; }
    public function get_product_id() { return 1; }
    public function get_product() { return $this; }
    public function get_sku($context) { return $this->sku; }
    public function get_id() { return 1; }
    public function get_name() { return 'Tea'; }
    public function get_total() { return 10; }
}
class WC_Order
{
    public function __construct(private int $id, public int $created, public int $modified, private string $sku = 'TEA', public string $status = 'completed') {}
    public function get_id() { return $this->id; }
    public function get_date_created() { return new Moment($this->created); }
    public function get_date_modified() { return new Moment($this->modified); }
    public function get_currency() { return 'PLN'; }
    public function get_items($type) { return $type === 'line_item' ? [new Item($this->sku)] : []; }
    public function get_shipping_total() { return 0; }
    public function get_total() { return 12.3; }
    public function get_refunds() { return []; }
    public function get_status() { return $this->status; }
    public function has_status($statuses) { return in_array($this->status, (array) $statuses, true); }
}

require __DIR__ . '/../../woo/agentready-connector/agentready-connector.php';

function check(string $what, bool $ok): void
{
    if (!$ok) {
        fwrite(STDERR, "FAILED: $what\n");
        exit(1);
    }
}
function state(): array { return get_option('agentready_connector_order_state', []); }

$now = time();
$options['agentready_connector_settings'] = ['owner' => 1, 'orders' => URL, 'currency' => 'PLN'];
foreach (range(1, 250) as $id) {
    $shop[$id] = new WC_Order($id, $now - 390 * DAY_IN_SECONDS + $id * DAY_IN_SECONDS, $now - 5000 + $id);
}

// The panel cannot be reached: nothing counts as sent, and the next run starts at the same place.
$online = false;
AgentReady_Connector::sync();
check('an outage is an error', state()['error'] === '0');
check('an outage sends nothing', state()['sent'] === 0 && $panel === []);
$since = state()['since'];
AgentReady_Connector::sync();
check('the next run starts at the same place', state()['since'] === $since);

$online = true;
AgentReady_Connector::sync();
check('then every order of the last 13 months arrives', count($panel) === 250 && state()['error'] === '');

// One order that the panel refuses does not stop the others.
$shop[251] = new WC_Order(251, $now - 100, $now - 100, 'BAD');
$shop[252] = new WC_Order(252, $now - 90, $now - 90);
AgentReady_Connector::sync();
check('a refused order is named', state()['refused'] === ['251'] && isset($panel['252']) && !isset($panel['251']));

// A cancelled order leaves the panel, also when the first try fails.
$shop[252]->status = 'cancelled';
$shop[252]->modified = $now - 10;
$online = false;
AgentReady_Connector::sync();
check('still there', isset($panel['252']));
$online = true;
AgentReady_Connector::sync();
check('a cancelled order is removed', !isset($panel['252']));

// An update from a version that sent 60 days sends the older orders once.
$panel = [];
$old = state();
unset($old['days']);
$old['last'] = '';
update_option('agentready_connector_order_state', $old);
AgentReady_Connector::sync();
check('an update sends the older orders', count($panel) === 250);
$before = $requests;
AgentReady_Connector::sync();
check('and only once', $requests - $before <= 1 && count($panel) === 250);

// One pasted code connects a shop: another address, store and key than those of the server environment.
AgentReady_Connector::disconnect();
check('a disconnected shop has nothing in the panel', $panel === []);
$code = fn (array $parts) => 'AR1-' . rtrim(strtr(base64_encode(json_encode($parts)), '+/', '-_'), '=');
$good = ['url' => 'https://other.example', 'store' => '12', 'key' => str_repeat('n', 43)];
$paste = function (string $text, bool $agree = true): string {
    AgentReady_Connector::configure('use_code', ['code' => $text] + ($agree ? ['agree' => 'on'] : []));
    return get_option('agentready_connector_notice');
};
check('no tick, no connection', $paste($code($good), false) === 'agree');
$currency = 'EUR';
check('another currency is refused', $paste($code($good)) === 'currency');
$currency = 'PLN';
foreach (['', 'AR1-abc', $code(['url' => 'https://other.example']), $code(['url' => 'http://other.example'] + $good), $code(['key' => 'short'] + $good)] as $bad) {
    check('a wrong code is refused', $paste($bad) === 'code' && !get_option('agentready_connector_code') && $panel === []);
}
check('a code with line breaks connects', $paste("  " . chunk_split($code($good), 60, "\n")) === 'connected');
check('the orders go to the new store at once', count($panel) === 250 && $asked === ['https://other.example/stores/12/insights/v1/orders', $good['key']]);
check('a second code needs a disconnect first', AgentReady_Connector::configure('use_code', ['code' => $code($good), 'agree' => 'on']) === false);

// The page in WordPress: totals from the panel, and a button that opens it.
$figures = ['orders' => 12, 'sales' => 120000, 'profit' => 30000];
$answer = ['code' => 200, 'body' => json_encode($figures)];
check('the summary comes from the panel', AgentReady_Connector::summary() === $figures && $asked[0] === 'https://other.example/stores/12/insights/v1/summary');
$before = $requests;
check('and is asked once in five minutes', AgentReady_Connector::summary() === $figures && $requests === $before);
delete_transient('agentready_connector_summary');
foreach ([[], ['code' => 500, 'body' => ''], ['code' => 200, 'body' => '"text"'], ['code' => 200, 'body' => '{"orders":1}']] as $answer) {
    check('an answer that is not a summary is no summary', AgentReady_Connector::summary() === null);
}
$token = str_repeat('t', 43);
$answer = ['code' => 201, 'body' => json_encode(['url' => "https://panel.other.example/open#$token"])];
check('the button gets a link', AgentReady_Connector::panel_link() === "https://panel.other.example/open#$token");
check('it says only who asks', json_decode($body, true) === ['wp_user' => 5, 'wp_name' => 'Anna Nowak']);
foreach (["javascript:alert(1)//open#$token", "http://evil.example/open#$token", "https://a.example/other#$token", "https://a.example@evil.example/open#$token", "https://a.example/open#short"] as $url) {
    $answer = ['code' => 201, 'body' => json_encode(['url' => $url])];
    check('a strange address is not opened', AgentReady_Connector::panel_link() === '');
}
$answer = ['code' => 401, 'body' => '{}'];
check('a refused key opens nothing', AgentReady_Connector::panel_link() === '');

AgentReady_Connector::disconnect();
check('the key leaves the shop with the connection', !get_option('agentready_connector_code') && !get_option('agentready_connector_summary'));
$before = $requests;
check('without a connection nothing is asked', AgentReady_Connector::panel_link() === '' && $requests === $before);

// Deleting the plugin removes what it saved, and only that.
update_option('agentready_connector_settings', ['owner' => 0]);
update_option('woocommerce_currency', 'PLN');
const WP_UNINSTALL_PLUGIN = 'agentready-connector/agentready-connector.php';
require __DIR__ . '/../../woo/agentready-connector/uninstall.php';
check('nothing of the plugin stays', !array_filter(array_keys($options), fn ($name) => str_starts_with($name, 'agentready')) && $options['woocommerce_currency'] === 'PLN');
echo "ok\n";
