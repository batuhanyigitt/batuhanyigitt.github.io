=== AgentReady: profit, bills and VAT for WooCommerce ===
Contributors: agentready
Tags: woocommerce, profit, accounting, analytics, reports
Requires at least: 6.5
Tested up to: 7.2
Requires PHP: 8.1
Requires Plugins: woocommerce
Stable tag: 0.8.0
License: GPL-2.0-or-later
License URI: https://www.gnu.org/licenses/gpl-2.0.html

See what your shop really earns after goods, delivery, fees and taxes. You need an AgentReady account. For shops that sell in PLN.

== Description ==

WooCommerce shows how much you sold. AgentReady shows how much of it stays with you, and what to do next.

This plugin connects your shop with your AgentReady panel. In WordPress you get one page, WooCommerce, AgentReady:

* orders, sales and profit of this month,
* orders and customers that wait for you,
* the next payment to the tax office, as an estimate,
* one button that opens the panel.

In the panel you find income and costs of every month, cash flow, bills, VAT and taxes, prices without a loss, stock, sales campaigns and an adviser that sorts the next steps by the money they bring.

The plugin only reads products and orders. It never changes them, it adds nothing to the pages of your shop, and your shop works the same when the panel is not available.

= You need an account =

The reports are made by AgentReady, a paid service with a free trial. The plugin itself is free and complete: it has no locked parts.

== External services ==

This plugin sends data to the AgentReady panel whose code you paste. It sends nothing before you paste a code, tick the box and press Connect.

What is sent, and when:

* Once a day: SKU, name, net price and stock of published products.
* Once an hour, for new and changed orders of the last 13 months: order number, date, status, products, quantities, net amounts, cost, shipping, total and refunds.
* When an administrator opens the page of the plugin: a question for the totals of this month.
* When you press Open the panel: the number and the display name of your WordPress user, so that the panel knows who asks.

What is never sent: names, addresses, e-mail addresses, phone numbers, notes and payment details of your customers.

The address of the panel is in your code and is shown on the page Connection. The company that runs your panel gives you the terms of use, the privacy policy and a contract for data processing (GDPR, article 28) together with your account.

You stop it with one click. Stop and delete sent sales also deletes the orders in the panel. Deactivating the plugin does the same, and deleting the plugin removes its settings from your database.

== Installation ==

1. In the panel open Settings, Shop connection, and create a code.
2. In WordPress open Plugins, Add plugin, and install AgentReady.
3. Open WooCommerce, AgentReady. Paste the code, tick the box and press Connect.

The first orders arrive in the panel within a few minutes.

== Frequently Asked Questions ==

= Can it slow down my shop? =

It does nothing on the pages that your customers see. Orders are sent in the background, once an hour.

= What happens when AgentReady does not answer? =

Nothing in your shop changes. The next hourly run sends what is missing.

= Who can see the money? =

In WordPress only administrators, and the person who connected the shop, see amounts. A shop manager sees the orders that wait and the button to the panel.

= Do I have to remember another password? =

You sign in to the panel with your password once. If you agree, WordPress opens the panel for you after that. An owner sees in the panel who can do this, and can take it back.

= Is this a replacement for my accountant? =

No. VAT and taxes are estimates from your orders and bills. A file with every sale and bill of a month saves your accountant work.

== Changelog ==

= 0.8.0 =
* A summary of the shop inside WordPress, and a button that opens the panel.
* Declares support for the newer order storage of WooCommerce.
* Deleting the plugin removes its settings.

= 0.7.0 =
* One pasted code connects the shop.
