# AgentReady platform: one product

One sign-in and one console for the jobs a WooCommerce store or agency does every day:

| Job | Console pages | Engine |
| --- | --- | --- |
| Decide on risky orders before they ship | Home, Orders, Waiting for you, Activity | CommerceFlow |
| Answer customers from the store's own policies | Messages, Knowledge base | CommerceFlow triage + KnowledgeCore; Gateway sends the e-mail |
| See what can happen in 3 to 12 months | Store simulation | Console (1,000 runs of 12 situations), Gateway |
| Try prices, costs and delivery rules on past orders | Order profitability, Free shipping, 30-day analysis | Console, Gateway |
| Know what the shop really earned | Home, Profit, Costs and goal | Gateway |
| Keep the books: income and costs, cash flow, bills, VAT and taxes, key figures, "can I afford it?" | Accounting | Gateway |
| Set prices, reorder stock, judge campaigns | Prices, Stock, Before a sale, After a sale | Gateway |
| Try everything with invented products and orders | Stores, Products and test orders | Gateway |
| See which products change, find and check new ones, build sets, limit ads | Sales check, Find a product, Check a product, Sell together, Ad budget | Gateway (ideas: + a hosted model) |
| Get the next steps by what they are worth, and answers that are counted | Your adviser | Gateway (questions: + a hosted model) |
| Draft replies and shop texts | Reply assistant, Text writer | Gateway + a hosted model |
| See a summary in WordPress and open the panel from there | WooCommerce → AgentReady | Plugin, Gateway |
| Check that AI shopping agents can read the storefront | Storefront readiness | AgentReady + Cloud reader |

## How it fits together

```mermaid
flowchart LR
    B[Browser] -->|session cookie| C[Console<br/>Next.js :3000]
    C -->|server only, Bearer session| G[Gateway<br/>FastAPI :8000]
    G -->|dashboard key| CF[CommerceFlow API :8001]
    G -->|2-minute JWT: store tenant + role| KC[KnowledgeCore API :8002]
    G -->|public HTTPS reads, with permission| S[Merchant storefront]
    G -.->|optional, own key: masked text and totals| AI[OpenAI or Anthropic API]
    W -.->|optional: masked tickets| AI
    W[CommerceFlow worker] -->|customer-clearance token| KC
    WC[WooCommerce] -->|signed webhooks| CF
    G --- P[(platform DB)]
    CF --- D1[(commerceflow DB)]
    W --- D1
    KC --- D2[(knowledgecore DB<br/>row-level security)]
```

- **Console** renders every page on the server. The browser holds one HTTP-only session cookie and nothing else:
  no module key, no token.
- **Gateway** owns organizations, stores, people, roles, sessions, readiness reports and an append-only event log.
  Every call names a store; the gateway checks membership and role first, then calls the module with its own
  server-side credential. A person outside the organization gets `404`, never a hint that the store exists.
- **One backend tenant serves one store.** A unique index in the platform database stops a second store from
  pointing at the same CommerceFlow deployment or KnowledgeCore tenant. Today CommerceFlow serves one store per
  deployment; KnowledgeCore separates tenants with PostgreSQL row-level security.
- **KnowledgeCore tokens** are minted per question, live two minutes and carry the store's tenant and the caller's
  clearance: owner and operator read as `staff`, a support agent as `support_agent`, and "answer as a customer" as
  `customer`. The question text is never written to the event log.
- **CommerceFlow's worker** gets a customer-clearance token for its store from a file written at start-up. It never
  holds the signing secret.

## Roles

| | Owner | Operator | Support agent |
| --- | :-: | :-: | :-: |
| Overview, messages and answers, knowledge base, reply assistant | ✓ | ✓ | ✓ |
| Change the shop rules for replies | ✓ | ✓ | |
| Orders, review queue, activity, runs | ✓ | ✓ | |
| Approve or reject a flagged order, stop any open order | ✓ | ✓ | |
| Run a storefront check | ✓ | ✓ | |
| Record or withdraw a merchant's permission | ✓ | | |
| Text writer | ✓ | ✓ | |
| Add, rename and delete stores; test products; profit, prices, costs, campaigns; calculators and simulation; accounting; the adviser; people; AI page | ✓ | | |
| Change your own password | ✓ | ✓ | ✓ |

## Run it

**Docker** (PostgreSQL with pgvector, every service, the console):

```sh
make demo        # or `make up` for an empty platform
open http://localhost:3000
```

`make demo` creates `.env` with random secrets, starts everything, seeds one agency with three synthetic stores
(Oakline Home with orders, tickets and documents; Bergwerk Outdoor and Lale Bebek with documents only), sends 40
synthetic orders, 6 tickets and 6 example messages that wait for an answer, and prints three sign-ins: owner, operator and support agent.

**Without Docker** (PostgreSQL 16 with pgvector 0.8, Python 3.12+, Node.js 20+):

```sh
make setup setup-console
make dev-demo    # POSTGRES_PASSWORD in .env must be the local postgres superuser password
make smoke       # end-to-end checks through the gateway and the console
```

Logs are in `.platform/logs/`, sign-in details in `.platform/demo-credentials.json` (mode 600).

## Finding your way in the panel

The panel has six parts and the settings. Each part has its own colour, in the menu, at the top of its pages and on the
Home page: orders and messages (blue), money (yellow), accounting (sand), sell more (peach), try and check (pink), AI
assistant (lavender).
Home ends with a list of every feature with one sentence each. **Find a feature** in the menu, or the key `/`, searches in
names and descriptions. `console/lib/areas.ts` is the one list that the menu, the tabs, the search and Home are made of; a
page that a role or a store does not have is missing everywhere.

An open page asks every 4 seconds whether anything changed (`GET /stores/{id}/pulse`: one small query). A new order, a
message or a change in WooCommerce then appears by itself, with a short notice. **Light** and **Dark** are in the menu.

## Accounting

Six pages for the owner of a PLN shop. Everything is a calculation in `accounting.py` and `taxes.py`, without AI.

| Page | What it counts |
| --- | --- |
| Income and costs | each month from sales down to what is left after tax. The result is the same as on *Months and forecast*. A CSV of one month for the accountant |
| Cash flow | the money in the bank for each day up to 12 months ahead: new orders, bills, monthly costs, stock that is bought again, VAT, income tax, ZUS, private withdrawals. Once more with 20% fewer orders |
| Bills | what has to be paid and what others owe. A supplier's bill for goods counts for VAT and cash, not for profit: goods are a cost when they are sold |
| VAT and taxes | VAT of sales (charged by WooCommerce) less VAT of bills, by month or quarter; income tax and health insurance; days to pay (20th and 25th, moved to the next working day); the three forms of income tax for one year |
| Key figures | break-even, margins, average order, returns, stock in days |
| Can I afford it? | a monthly cost, one purchase or a loan, on the same cash flow |

All tax amounts are estimates and the pages say so. The rates of a year are in `taxes.py`: check them every January
(lowest health insurance, the deduction of the flat tax, the health insurance of the lump sum, which ZUS publishes in
January).

## The adviser

`adviser.py` looks for the next steps and sorts them by what they are worth: a price below cost, a product that sells out,
stock that nobody buys, late invoices, taxes to pay, cash that gets short, a cheaper form of tax. This works **without AI**.

With an AI key the owner can also ask in any language. The model gets the figures and a list of calculators (another price,
a discount, more or fewer orders, a monthly cost, a purchase, a loan, chosen days, break-even). It never does arithmetic:
it names a calculation, the gateway does it, and the page shows the result next to the answer. A bill that the owner
pastes becomes a filled form; nothing is saved before *Save*.

A bill can carry the name of a person. The model sees `[rent 1]` instead of the name of a bill or a cost, and the gateway
puts the name back into the answer.

## The page in WordPress

WooCommerce → AgentReady shows totals of this month (`GET /stores/{id}/insights/v1/summary`, asked at most every five
minutes, amounts only for administrators) and **Open the panel**. The button asks for a link that works once and for one
minute. The first time the panel asks for the password; then the person can agree to be remembered, and the next click
signs in directly. An owner sees and removes these people under *Shop connection*. A new password, a new code or
disconnecting removes them too. Whoever takes over the WordPress of a shop could use this way in, so it is off until a
person agrees to it.

The panel is never shown inside WordPress: `frame-ancestors 'none'`, and the rules of WordPress.org do not allow it.

## Checks of an order

Every open order is checked before it is "Ready to ship". An order with a finding waits under **Waiting for
you**, and in WooCommerce it goes on hold, also when it was paid or is cash on delivery.

**The panel and WooCommerce always say the same.**

| What happens | The other side |
| --- | --- |
| Approve in the panel | WooCommerce: *Processing* again |
| Reject in the panel | WooCommerce: *Cancelled*, and the products are back in stock. A payment is **not** returned by itself: use *Refund* in WooCommerce |
| Send a held order on in WooCommerce (*Processing* or *Completed*) | The panel: approved by WooCommerce |
| Cancel or refund it in WooCommerce | The panel: rejected by WooCommerce |
| Open a rejected order again in WooCommerce | The panel: approved by WooCommerce |

The customer gets no e-mail about these changes. A payment message that arrives late does not end a hold. When WooCommerce
cannot be reached, the order page says so and has a button to send the decision again. `make wordpress` also cancels orders
that were rejected before this worked (`python -m commerceflow.cli review-notes --cancel-rejected`).

| Check | Finds |
| --- | --- |
| Address | an empty part, a postcode in the wrong form, a postcode or a town that does not exist, a postcode of another town, no house number, a street typed at random |
| Name | a name typed at random, such as "asdf qwer" |
| Countries, amount, pieces, total | paid in one country and sent to another, 2,000 PLN or more, 10 pieces or more, a total that does not add up |

Postcodes and towns are known for Poland, Germany, Czechia, Slovakia and Austria (GeoNames). Other countries get the
check of the form and of random typing. Nothing leaves the server. **The limit:** an invented street in a real town with
the right postcode passes, so **Orders → the number of an order** shows the name, the address, the products and every
check, and **Stop this order** puts an order on hold that no rule stopped. After an update, open orders from before the
address check are checked once.

## Messages

**Messages** holds what customers wrote, with the number of unanswered ones in the menu. A message has a suggested answer
that a person can use, change or ignore. With SMTP settings the answer leaves as an e-mail from the platform's address,
with the person's own address for the reply. Without them, or without the customer's address, the answer is saved and the
page says that no e-mail left. Messages arrive over `POST /tickets` of CommerceFlow with `TICKETS_API_KEY`:
`{"subject", "body", "order_id", "customer_name", "customer_email"}`, the last three optional. The demo account can add
example messages.

## Calculators and simulation

**Order profitability**, **Free shipping**, **30-day analysis** and **Store simulation** read the same orders from one of
three sources: the connected shop, a file, or an example.

A file is CSV or .xlsx with up to 10,000 rows, one for each order or each product line, in any column order. The panel
finds the columns by their names (English, Polish, German, Turkish) and shows them for a correction. The WooCommerce
export under Analytics → Orders works as it is. Names and e-mails of customers become numbers in the browser and are not
sent. One file is kept for each store; a new one replaces it.

The simulation runs 12 situations 1,000 times over the next 12 months, with 15 numbers: orders, average order, growth,
ups and downs, seasons, goods, returns, delivery, delivery paid by the customer, packaging, payment fee, ads, rent and
software, wages, and the money today. It starts from the real orders and the costs under **Costs and goal**, or from
numbers that the owner types. Taxes, loans and money for stock are not included.

## Stores and test shops

**+ Add a store** in the menu starts four steps: choose, name it, connect, ready. Only an owner sees it.

| | Test shop | WooCommerce shop |
| --- | --- | --- |
| Data | invented products and orders | real sales, sent by the WordPress plugin |
| After adding | opens **Home**, which shows the next step | open **Settings → Shop connection** |
| Can be deleted in the console | yes, with everything in it | no |

The shortest way to see everything: **Open the example shop** on Home or in Settings → Stores. One click makes a coffee shop
with two months of sales, a sale that lost money, a cost and a goal. A second click opens the same shop.

**Products and orders** has three parts:

1. **Products.** Add your own, fill the shop with 8 samples (coffee, cosmetics or home), or let AI invent up to 20.
   The price includes VAT, the cost does not. A test shop holds 200 products.
2. **Many orders at once.** Up to 300 orders spread over up to 365 days, with a coupon, returns and a delivery price.
   These orders do not take pieces from the stock.
3. **One order.** Fill a basket, use a coupon, and see what the shopper pays and what the shop earns. This order takes
   the pieces from the stock.

A new test shop starts with these costs per order: delivery 13.00 PLN, packaging 1.50 PLN, payment 1.5%. Test orders have
the same form as orders from the plugin, so the profit, campaign and discount pages treat both alike. A test shop cannot
be connected to WordPress, and a real shop cannot receive test orders.

## WordPress shop on this computer

`make wordpress` starts the platform with its demo data and, next to it, a real WordPress with WooCommerce:

| | Address |
| --- | --- |
| Shop | http://localhost:8090 |
| WordPress | http://localhost:8090/wp-admin, user `admin`; the command prints the password |
| Panel | http://localhost:3000, store **Oakline Home** |

The shop has 9 products with costs and the sales of the last one to two months. It uses the same plugin zip that a customer
downloads, over HTTPS inside Docker, so this tries the real path: products, stock and sales go to the panel, unusual
orders wait **On hold** in WooCommerce, a yes in the panel releases them and a no cancels them.

Try it: buy something with **Cash on delivery**, then open **Profit** and **Waiting for you**. Orders over 2,000 PLN, ten or
more pieces of one product, a different billing and delivery country, or an address or name that looks invented are
unusual.

**Test orders** in the WordPress menu makes more: up to 500 orders of today, of which about one in twelve needs a
decision, or the sales of the last 1 to 12 months with 30 to 100 orders each. Then open **Profit → Months and forecast**.

`make wordpress` again keeps the shop as it is and gives it a new key. `make wordpress-stop` switches it off and keeps its
data. `python3 scripts/check_wordpress.py` buys like a visitor, once with an invented address, and follows the orders; CI runs it on every push.

Three things differ from a real shop, all in `deploy/wordpress/shop.php`: sales are sent after each order instead of once
an hour, no e-mails leave, and the certificate belongs to this computer. The file does nothing outside a local shop. The
command stops if `.env` already names a real shop (`WOO_BASE_URL`). The orders of the demo data (1001–1040) are in
no shop, so the command removes them; `make demo` loads them again.

## Profit

**Profit** shows 7, 30, 90, 180 or 365 days: profit, net sales, margin, orders at a loss, the change against the days before, a
column for each day (each week from 90 days on), where the money goes, the best and the weakest products, and the ten worst
orders. Delivery, payment and packaging are shared between the products of an order by sales value. An order with an
unknown product cost is left out and counted separately, never guessed. The CSV has one line per order, with semicolons
and decimal commas for Polish spreadsheets. Up to 5,000 orders are read. For 7 and 30 days the period before is compared;
orders are kept for 25 months. An earlier period is compared only when the shop was open for all of it. **Print or save as PDF** prints the report without the menu.

### Months and forecast

**Profit → Months and forecast** shows the last 3 to 24 calendar months and what the next 1 to 12 may bring:

- The month that runs now is marked "so far". A first month that began in the middle is marked too. Neither is used for
  the forecast. Earlier months are compared up to the same day.
- The forecast is a calculation, not AI. Recent months count more, a trend fades out, and with twelve full months half of
  the usual difference of each month is used (a weak summer, a strong December). Sales and profit follow from the average
  order of the last three full months. Three full months are needed.
- The range comes from the misses this method would have made in the past months of the same shop. In invented shops the
  real month was inside it about 8 times out of 10. It knows nothing about a new competitor, a price change or a campaign.
- **What to buy** turns the forecast into pieces of each product, next to the stock of today.

### Prices and stock

For each product: the price now, the lowest price that does not lose money, the price for the margin you choose, and what
it really earned in 30 days. The lowest price with VAT is

`(purchase cost + share of delivery and packaging) / (1 − payment fee × (1 + VAT)) × (1 + VAT)`

The share per piece is what delivery and packaging cost in the last 30 days, less what shoppers paid for delivery, divided
by the pieces sold. The price for a margin takes that margin off the same bottom line. One VAT rate applies to the whole
table: choose 23, 8, 5 or 0%.

The stock view divides the stock by the sales of the last 30 days (at least 7 days when the shop is new). **Order soon**
means 14 days or less. **Order for 30 days** is what is missing to cover the days you choose. Prices and stock come from
the WordPress plugin once a day, or from **Products and orders** in a test shop.

### Costs and goal

Ads, rent, software and other costs that belong to no order, without VAT. A monthly cost counts for each of its days, a
single payment on its own day. **Stop** ends a monthly cost today and keeps the past. The goal is one amount for each
calendar month, compared with the profit after all costs. The amount needed per day includes the costs of the days left.

The profit page then shows what is left after all costs and, when there are ads, the ad cost per order and the sales
needed for each 1 PLN of ads.

### Sales check

Compares the last 30 days with the 30 days before, or shorter equal halves when the shop has less history (at least 7 days
each). A product **sells more** or **sells less** only when the pieces change by a quarter or more and the change is large
for that number of pieces (its square is at least twice the total), so a step from 4 to 6 pieces is not a trend.
**Stopped** needs 3 pieces before and none now. The table of hours counts whole weeks in Polish time.

### Grow sales

- **Find a product**: a hosted model suggests products from what already sells. It writes no price, supplier or demand: an
  answer with a figure that is not in the data, or with a product the shop already has, is refused. Without AI the page
  gives ready searches on public websites. The links open in the browser; the platform reads nothing from these sites.
- **Check a product**: one piece, each cost on its own, for the own shop and for marketplaces whose fee the owner types.
  A returned piece goes back on the shelf and loses its delivery, packaging and fee. **Most you can spend on ads** is what
  all pieces leave together. Only the typed values are stored (`store_ideas`), the result is calculated again each time.
- **Sell together**: pairs from the orders of the last 90 days. A set pays once for delivery and packaging.
- **Ad budget**: the price of a click divided by the share of visitors who buy is the cost of one sale.

### Campaign results

A saved campaign (1 to 45 days) is compared with the same number of days right before it: orders, net sales, profit, less
the ads of the campaign. It creates no coupon in the shop. The result of a finished campaign is stored, because orders
are read for 90 days. In a test shop **Try it with test orders** sells the campaign days again with the discount and
more or fewer orders.

### Needs your attention

The overview lists open problems for the owner: products and orders at a loss, products sold out or ending within 14 days,
a month behind the goal, a campaign that earned less than the days before, unknown product costs, and three days without a
new order from a connected shop.

## People

**People** (owners only) adds a person to the organization with a role, changes the role, makes a link to a new password
and removes access. The link works once: 7 days for an invitation, 24 hours for a new password. It is shown once, and an
invitation also goes out by e-mail when a mail server is set. Nobody but the person ever knows the password. An owner cannot
change their own access, so one owner always stays. A person who also works in another organization keeps the password: only
they can change it, under their name at the bottom of the menu.

**Forgot your password?** on the sign-in page sends a link that works for one hour. The answer is the same for an address
without an account. Without a mail server the page says to ask an owner, and `make reset-link` helps an owner who is locked
out. The secret part of every link is after the `#` sign, so no server log contains it, and only its hash is saved.

### E-mail

Set these in `.env` and restart. `make mail-test` sends one message.

| Setting | Example |
| --- | --- |
| `SMTP_HOST`, `SMTP_PORT` | `smtp.example.com`, `587` (STARTTLS) or `465` (TLS) |
| `SMTP_USER`, `SMTP_PASSWORD` | from the mail provider |
| `MAIL_FROM` | `hello@example.com`. The domain needs the SPF and DKIM records of the provider. |

At most 3 messages an hour go to one address, and 20 requests an hour are accepted from one place.

## New customers and plans

`SIGN_UP=on` (needs e-mail) opens *Try it for free* on the sign-in page. Nothing is created before the person opens the link
from the e-mail. Then the shop starts with a trial of 14 days.

| Plan | WooCommerce shops | People |
| --- | --- | --- |
| Trial | 1 | 10 |
| Starter | 1 | 3 |
| Growth | 3 | 10 |
| Agency | 25 | 50 |

The second shop is always paid: it needs a bigger plan. People see only the stores of organizations that they belong to, and
somebody with one store sees no store list at all. Every plan has every feature, and test shops are free. The numbers are in `gateway/src/agentready_gateway/plans.py`. A
customer with a plan uses only their own AI key, never the one in `.env`. Organizations made with `make new-store` or the
demo have no plan and no limits.

When a plan ends, the pages close except Plan, Stores, People and My account. The server refuses new data with status 402,
also from the shop plugin. Nothing is deleted.

**Payment by bank transfer:** set `SALES_EMAIL`, send the invoice yourself, then run `make customer-plan`.

**Payment by card (Stripe):** the prices on the Plan page are read from Stripe, so they are always what is charged.

1. In Stripe create one product with a monthly price for each plan. Decide there about VAT (Stripe Tax).
2. In Stripe → Settings → Billing → Customer portal allow changing the card, the plan, and cancelling.
3. Add a webhook to `https://<your domain>/webhooks/stripe` with the events `checkout.session.completed` and
   `customer.subscription.created`, `.updated`, `.deleted`.
4. Put `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` and `STRIPE_PRICE_STARTER`, `_GROWTH`, `_AGENCY` into `.env`. Start with
   the test keys, pay with a test card, then change to the live keys.

The message from Stripe is only a hint: the gateway reads the subscription back before it changes a plan. After a failed
payment the panel stays open for 7 days. This was tested against a stand-in for Stripe, not yet with a real account.

**A customer leaves:** `make export-customer ID=<number>` writes all data to `customer.json`, `make delete-customer` deletes
the organization, its shops, and people who work nowhere else. The append-only history keeps numbers and names of shops.
Backups keep the data for about 5 weeks more. Order reviews and tickets are in the CommerceFlow of that shop: delete its
database too.

## Add a real store from the terminal

This also creates a separate sign-in for the shop's owner. With the platform running (`make demo`, `make up` or `make https`):

```sh
make new-store
```

It asks for the shop's name, address, owner and password, and creates everything in one step. The password is typed
hidden, or press Enter to have one made. Nothing is created when you stop half way. The new owner sees this shop only.
A known e-mail address gets the new shop on the same account, with the same password.

Then sign in as the owner, open **Settings → Shop connection**, choose **Create store key**, and follow
[Connector sync](#connector-sync-050). Profit, campaign and discount pages need nothing else.

**The shop's own policies.** Put PDF or text files into these folders, using the store number the command printed,
then run `make store-docs STORE=4`:

| Folder | Who gets answers from it |
| --- | --- |
| `stores/4/public` | everyone, also in the customer view |
| `stores/4/support` | support agents, operators, owners |
| `stores/4/internal` | operators and owners |

A file outside these folders is refused, and so is a scan without text. Run the command again after a change: removed
files disappear from the answers. Git ignores `stores/`, and the loaded text is part of the nightly backup.

`make new-password` gives a person a new password and ends their open sessions.

**Order reviews and support tickets** need a CommerceFlow deployment of their own for each shop. The demo shop uses the
one in `compose.yaml`. On an installation without demo data, connect it by hand:

```sh
docker compose exec gateway python -m agentready_gateway.cli create-store --organization 1 --name "Shop" \
    --currency PLN --commerceflow-instance default
```

Point the store's WooCommerce webhook at `http://<host>:8001/webhooks/woocommerce` with `WOO_WEBHOOK_SECRET` from
`.env`; see [CommerceFlow](../commerceflow-ai/README.md) for the read-only and notes-only WooCommerce users. The ticket
worker holds a token for this shop's public documents only. Every start renews it for a year.

Storefront checks run only after an owner records the merchant's written permission in the console.

## Languages

The console speaks English and Polish. It follows the browser's language, and the switch is at the bottom of the menu
and on the sign-in page. `console/lib/pl.ts` holds the Polish texts, with the English text as the key. `npm run lint`
fails when a text on screen or a gateway message has no Polish version, or when the placeholders differ.

The WordPress plugin follows the language of the shop. Its texts are in
`commerceflow-ai/woo/agentready-connector/languages`. After a change run
`python commerceflow-ai/scripts/build_translations.py`. A test checks both files.

No native speaker has reviewed the Polish texts yet.

## AI

AI runs at a provider's API, with your own key. No model runs on this computer or on the server. Without a key everything
else works: calculations, order rules, rule-based ticket drafts, and quoted answers from the knowledge base.

An owner connects AI in the console: **Settings → AI connection**, paste the key, **Try and save the key**. One small call
tries it first, and a key that does not work is not saved. The key serves all stores of that organization. It is stored
encrypted with `AI_KEY_SECRET` from `.env`, is never sent back to a browser, and is part of the database backup only in
this encrypted form. After a restore next to another `.env`, paste the key again.

The terminal can set one key for the whole platform instead. The key of an organization comes first. The demo's order
review and ticket triage use only this one:

```sh
make ai-key     # asks for the provider and the key, hides the key, writes .env and restarts the services
make ai-test    # one small call, to see that the key and the model work
make ai-check   # ten invented support messages, with the cost
```

`make ai-key` offers OpenAI (`gpt-6-luna`) and Anthropic (`claude-haiku-5-5`), and turns AI off again with 3. The key stays
in `.env` on this computer. For another provider with OpenAI's API set
`OPENAI_BASE_URL`.

| Feature | What is sent |
| --- | --- |
| Explain the profit or a campaign | totals and product names; no order, no date of a sale |
| Find a product | names, prices with VAT and sold pieces of the products, which ones grow or fall, and the wish without personal parts; no profit, no order |
| Your adviser | the question without personal parts; totals by day, month and product, prices, stock, costs, goal, campaigns, taxes, money in the bank, amounts of open bills; no order, no name of a bill |
| Explain the books | totals of the months, taxes, money in the bank, amounts of open bills; no name of a bill |
| Text writer | the product name and the facts typed for it |
| Reply assistant | the message without names, contacts and addresses, and the matching shop rules |
| Knowledge base | the question without personal parts, and matching public or support documents |
| 30-day report chat | allow-listed totals and the question |
| Invent test products | the one-line description |
| Support tickets (worker) | the ticket without personal parts |

Checks on every answer, in the gateway and not in the prompt:

- **Figures.** An explanation or a reply that contains a number which is not in the data that was sent is refused. The model
  gets one more try, then the page says so. Rounded figures are accepted.
- **Sources.** An answer from documents must name documents that were really sent. Otherwise the page quotes sentences, as it
  does without AI.
- **Internal documents** never leave the server, also for an owner. The page then says which documents were searched.
- **Personal data.** Messages go through `commerceflow/llm/mask.py`. A message that still looks personal is not sent.
- **Limit.** `AI_MONTHLY_CALLS` (1000 a month for the whole platform) is counted before each call. Set a spending limit at
  the provider as well: this limit counts calls, not money.

The **AI** page shows the provider, the model, the calls used and the usage of each feature, and tests the connection.

The knowledge base without AI finds passages with PostgreSQL full-text search, inside row-level security, and quotes whole
sentences. Measured on the 40 golden questions (`python -m knowledgecore.cli eval-extractive`):

| | Result |
| --- | --- |
| All answerable questions: key fact quoted | 19 of 24 (11 before the list of shop words in four languages) |
| German, Polish and Turkish questions about English documents, first try on 25 unseen ones | 13 of 25, once a wrong line, otherwise "not found" |
| Unanswerable or not allowed: abstained | 14 of 16 (the other 2 quote public text; nothing private is reachable) |

The answers written by a hosted model have not been measured on these questions yet. The folders `knowledgecore-ai/evals`,
`sandbox` and the `agentready` command line still contain experiments with local models. The platform does not use them.

## Not built yet

- More than one store per CommerceFlow deployment (CommerceFlow tables have no store column yet).
- Single sign-on (SSO) and two-step sign-in.
- Order checks and messages for a new shop by itself. Its profit, prices, stock and calculators work after one pasted code;
  order checks still need a webhook, two users and the first point of this list.
- Sending the customer a question from the review page. The operator writes from the shop's own mailbox.

## Group 1 operations

- **Overview → Analyze 30 days** processes a single-currency, one-SKU-per-order CSV. Use anonymous codes. It does not derive costs or inventory from webhooks. Report chat understands English, Polish, German and Turkish and answers in the language of the question. Without AI the answer is a calculated template. With AI see [AI](#ai).
- **Store analyzer → Daily competitor watch** stores one domain per store and the latest two successful public snapshots under .platform/watch. The single gateway process checks due entries every 30 seconds. Checks normally run every 24 hours. Timeouts, network errors and HTTP 502–504 trigger two retries after 15 and 60 minutes respectively before reverting to daily checks. Resuming the same target keeps its last successful snapshots. An unavailable page preserves the last good snapshot. Pause before replacing a target if the old comparison is still needed. This is a local, single-instance scheduler.
- **Chromium mystery shopper** runs with AR_STORE_ID=<store-id> make shopper after installing the project's browser test environment. Set PY to the Playwright Python executable and SHOPPER_CHROMIUM to the Chromium executable if the default browser is unavailable. It always uses the synthetic checkout fixture. Only the aggregate market checks in .platform/qa/<store-id>/latest.json are shown, scoped to that store. Unscoped legacy files are ignored.
- **Order sync** is opt-in. Use a dedicated CommerceFlow deployment for one store, never a seeded demo database. Configure WOO_BASE_URL (trusted HTTPS store), WOO_AUTH_USER and WOO_AUTH_PASSWORD (read-only credentials) in the private environment. After approval for the initial import, start the woo-sync Compose profile service against the running stack with docker compose --profile woo-sync up -d --no-deps woo-sync. The first run ingests changes from the previous 30 days. Later runs use a five-minute overlap and poll every 15 minutes. The same ingestion rules as webhooks apply. A single process locks the cursor. Invalid orders, missing page counts and inconsistent pagination stop the sync without advancing the cursor. The next cycle replays the interval using webhook deduplication. Monitor completion and the timestamp in .platform/sync/orders. Stop with docker compose --profile woo-sync stop woo-sync. Stopping does not undo imports.

### Order contribution preview (PLN)

`POST /stores/{store_id}/insights/v1/contribution` accepts one complete order snapshot from a signed-in owner.
The gateway checks store membership and computes the result without saving or fetching orders.
Treat it as a calculation on supplied data, not a verified accounting record.

```json
{
  "order_id": "A", "currency": "PLN", "occurred_at": "2026-02-01T10:00:00+01:00",
  "shipping_collected": 1000, "carrier": 1500, "payment": 500, "packaging": 200,
  "lines": [
    {"line_id":"1","sku":"a","qty":2,"net_sales":12000,"unit_cost_at_sale":4000,
     "cost_source":"import","cost_valid_from":"2026-01-01T00:00:00Z"},
    {"line_id":"2","sku":"b","qty":1,"net_sales":8000,"unit_cost_at_sale":5000,
     "cost_source":"manual","cost_valid_from":"2026-01-01T00:00:00Z"}
  ],
  "refunds": [{"refund_id":"R","amount":5000,"recovered_cost":3000,"extra_cost":500}]
}
```

All amounts are nonnegative integer grosz excluding tax. Use net line totals after discounts and before refunds,
unit costs effective at sale (source manual, woo or import), and order-level fees once. Include the UTC offset.
Only count recoverable inventory cost on returns. The example yields 5800 before refunds and 3300 after.
The signed breakdown sums to contribution. Supply 1–500 lines and up to 500 refunds per request.
Use stable line IDs even when SKUs repeat. An optional variation_id distinguishes variants.
Identical IDs with identical data count once per order snapshot. Conflicts and excessive refunds return 422 invalid_order.
Malformed fields return 422 invalid_request. Access errors are 401 (session), 403 (role) and 404 (inaccessible store).
Missing or future costs and non-PLN currencies return 200 with issues, null contribution and null breakdown.
Use costed_lines divided by line_count for coverage.

The older CSV endpoint is unchanged. Map order to order_id, sku to sku and units to qty.
Do not infer net sales, historic unit costs or split shipping fees from subtotal, cost, shipping, quoted or charged
without verifying their scope and tax treatment. Obtain line IDs and sale dates from the source.
Omit buyer and current stock. Resubmit the entire snapshot on retry.

### Batch contribution preview

Owners can POST a JSON object with one string field, `data`, to
`/stores/{store_id}/insights/v1/contribution/csv?offset=0&limit=25`.
Send a complete UTF-8 CSV per request. No orders are saved. The existing console upload still uses the original endpoint.

Example v2 data for a 5800 grosz contribution before refunds:

```csv
order_id,line_id,sku,variation_id,qty,net_sales,unit_cost_at_sale,cost_source,cost_valid_from,occurred_at,currency,shipping_collected,carrier,payment,packaging
A,1,a,,2,12000,4000,import,2026-01-01T00:00:00Z,2026-02-01T10:00:00+01:00,PLN,1000,1500,500,200
A,2,b,,1,8000,5000,manual,2026-01-01T00:00:00Z,2026-02-01T10:00:00+01:00,PLN,1000,1500,500,200
```

Use the single-order field conventions above. Repeat identical order fields from occurred_at onwards.
Fees count once even for nonadjacent lines. For v2 returns see the optional events below.
The original v1 header is also accepted:

```csv
order,buyer,sku,units,stock,subtotal,cost,shipping,quoted,charged
1,B,C,2,4,50,20,5,55,55
```

V1 assumes one line per order and decimal PLN in a PLN store. Its legacy estimate is charged minus shipping
and cost (3000 grosz here). Confirm the currency before upload. Both versions return integer grosz.
The input limit is 1,000,000 characters, 5,000 data records and 500 distinct lines per order.
Invalid headers, missing order IDs, malformed quoting and file limits reject the request with 422.
A conflicting line, inconsistent order fields, unsupported currency or incomplete cost excludes the entire order.
Rejected rows include all records of excluded orders. Otherwise exact repeats count as duplicates.
Input rows equal accepted plus duplicate plus rejected rows. Contribution is null if no order qualifies.
Review entries identify the first blocking line per order. Resubmit the same data with next_offset as offset
for subsequent pages (limit 1–100). Totals always cover the whole input.

The v2 response includes an orders page with the same per-order breakdown as the JSON preview.
Use next_order_offset for accepted orders and next_offset for excluded orders. Each query applies offset
and limit to both collections. V1 cannot supply the breakdown and returns an empty orders page.
PLN store owners can open Overview → Profit, customers & stock → Order contribution to paste v2 data.

Net revenue is discounted, tax-exclusive product sales plus shipping collected less refunds.
Expenses are quantity times historical unit cost, plus carrier, packaging, payment and extra return costs,
less recovered inventory cost. Each order fee counts once. Do not subtract discounts again.
All intermediate amounts use exact integer grosz. Only margin_percent is rounded, using Decimal half-up
to two decimal places after dividing contribution by net revenue and multiplying by 100. It is a string,
or null for zero revenue or an uncosted order. The v2 example gives 210.00 PLN revenue, 152.00 PLN expenses,
58.00 PLN contribution and 27.62% margin. Without return events the CSV preview excludes refunds.

### Optional return events for v2

The CSV request also accepts a `returns` array (up to 500 line events). The owner can paste this array
in Overview → Order contribution. Amounts are integer grosz in PLN. For example:

```json
[{"order_id":"A","line_id":"1","refund_id":"R1","occurred_at":"2026-02-05T12:00:00Z",
  "qty":1,"product_amount":5000,"shipping_amount":0,"extra_cost":500,"condition":"resalable"}]
```

Use a stable, distinct refund_id for each line event within a store and order. Split shared charges once.
Duplicate events count once. Conflicting IDs, pre-sale dates, unknown lines and cumulative excess quantities,
product refunds or shipping refunds exclude the order for review. Only resalable units recover historical cost.
Damaged and unknown units recover zero. The order ledger is chronological. Missing orders appear in
pending_orders (next_pending_offset paginates IDs). No pending state persists. Resubmit the entire snapshot.
The console sample uses unit costs of 3000 and 7000 grosz. It yields 58 PLN before returns, 33 PLN after
one resalable return and 3 PLN for a damaged return. No WooCommerce refunds are issued.

### Data quality and sale-time costs

The owner-only CSV preview accepts an optional cost_history array for v2 (up to 5,000 entries).
For example, omit the unit cost on a CSV line and supply this field alongside data.

```json
{"cost_history":[{"sku":"a","currency":"PLN","unit_cost":3000,"cost_source":"import","cost_valid_from":"2026-01-01T00:00:00Z"}]}
```

Include variation_id for variants. Explicit unit costs take precedence. Blank unit costs use the latest
matching SKU and variation effective at or before sale. Conflicting versions at the same instant return 422.
The order cost_basis records the selected source, timestamp and amount. A later price cannot change an earlier
sale. This preview does not persist snapshots. Preserve your input version to reproduce corrections made retroactively.

quality.coverage_percent divides calculated orders by valid unique orders. Missing, zero or invalid sale costs
and unsupported currencies count as incomplete. Malformed or conflicting orders are rejected outside this denominator.
No valid orders means null coverage. No calculated orders means null contribution. The original review codes remain
available. quality.fixes supplies detailed reasons on the same page as review. Foreign amounts are never converted.
### Historical replay (T05)

POST the complete [synthetic reference request](../gateway/tests/replay_t05.json) to
`/stores/{store_id}/insights/v1/replay` as a signed-in PLN store owner. Use the same anonymous v2
CSV, return events and optional cost history as the contribution preview. Select orders in the CSV.
Supply inclusive start and end dates (YYYY-MM-DD), an IANA timezone, cost_version and rules
(`baseline-v1` only). Dates select sales. Include only return events known at the snapshot cutoff.
Keep the request file privately to repeat the run. The server stores no snapshot or order data.
The SHA-256 snapshot ID covers the authenticated store and normalized body, including exact CSV text.
Pagination (offset, limit 1–100) does not affect identity or totals.

Reference uses the existing contribution calculation. Trial independently adds line margins and
return adjustments with shipping and fees counted once. No new discount applies.
Expect A = 3300 and B = 2800 grosz in both runs, total 6100 and zero differences.
Only matched orders are eligible. Check excluded orders and pending returns separately.
Rows without a usable sale date remain in the exclusion list for correction.
Missing credentials, wrong role, hidden store and invalid input return 401, 403, 404 and 422 respectively.

### Free shipping comparison

The page Free shipping uses the calculators above. This endpoint stays for a v2 CSV. Supply a positive flat shipping_fee in grosz (up to 1000000) to the replay
endpoint to compare 150 and 200 PLN on the same baseline snapshot. All product
lines count after discounts, excluding tax and before returns. Equal qualifies.
The shipping change is the difference between the two modeled customer fees.
Carrier, payment fees, returns and order volume stay fixed. No lost sales are
estimated. Use display_vat_bps for a uniform display tax rate. Do not use for pre-coupon thresholds. No store
settings change. A missing or mismatched baseline blocks the simulation.

### Discount optimizer (T06)

PLN store owners can POST to `/stores/{store_id}/insights/v1/optimizer?offset=0&limit=10`.
Each SKU is a separate one-unit basket. Use tax-exclusive integer grosz and whole
percentage points. Include all fixed per-order expenses, including carrier cost,
in cost. Omit shipping for no customer charge.

```json
{"products":[{"sku":"A","list_price":10000,"cost":6000}],"target_percent":25,"step_percent":1,"max_percent":50}
```

This returns a best discount of 20% and a next_rejected step of 21%.
Optional shipping (e.g. {"threshold":15000,"fee":1500}) adds customer revenue
only below the threshold after rounding the discounted price half up.
Every step from zero through the cap is evaluated against contribution divided
by positive revenue. A null best means no offer qualifies, including full price.
A null next_rejected with a best means the grid ended. No changes are published.
Send 1–500 products. Follow next_offset with the same body (limit 1–25).
Each page includes exceptions_csv with its own header. Invalid fields and
non-PLN stores return 422, insufficient permissions 403, inaccessible stores 404.

### Coupon preview

PLN store owners can POST to `/stores/{store_id}/insights/v1/coupons`. This
read-only simulation accepts 1–100 unique lines and 1–20 ordered coupons.
Amounts are tax-exclusive line totals in grosz. Dates use YYYY-MM-DD.

```json
{"as_of":"2026-02-01","lines":[{"line_id":"a","sku":"A","categories":["beans"],"amount":10000}],
 "coupons":[{"kind":"percent","code":"SAVE","percent":20},{"kind":"fixed","code":"TEN","amount":1000}]}
```

| Priority | Rule |
| --- | --- |
| 1 | Any pricing_engine other than standard returns staging_required without a price. |
| 2 | Apply percentage coupons before fixed-cart coupons. Both input orders give 70 PLN. Within each type sort by amount ascending unless sequential=true. Trace position is the original input index. |
| 3 | Reject repeated codes ignoring case, including previous rejected attempts. A stackable=false coupon cannot coexist with an accepted coupon. |
| 4 | Check inclusive valid_from and valid_until against as_of. Check minimum against the original displayed basket. Percentage coupons skip excluded products. A fixed coupon is refused as a whole when an excluded product is in the basket (excluded_item_in_basket). |
| 5 | Percentages use the original eligible prices, or the remaining ones with sequential=true. Each line rounds down, the basket total rounds half down, and spare grosz go one per unit to the most expensive units first. A fixed coupon is split evenly per unit, not by price, and never exceeds the eligible value. |
| 6 | Optional shipping uses threshold and fee in grosz. shipping_basis selects before or after (default) all coupons, including excluded products. Equality qualifies for free shipping. For one 23% VAT rate set display_vat_bps=2300 on the basket when the shop shows gross prices (minimum spend and free shipping use that total), and price_vat_bps=2300 when it also enters gross prices: a 50 PLN coupon then lowers net sales by 40.65 PLN. shipping.display_vat_bps still works. Replay uses top-level display_vat_bps. Revenue stays net. Mixed tax rates need staging. |

These rules match 300 carts recorded in WooCommerce 11.4.0
(gateway/tests/data/woocommerce_11_4_coupons.json), exactly for net shops and
within 3 grosz for gross shops, where the net input is already rounded. Before
trusting a newer WooCommerce version, replay them in a throwaway shop with
`wp eval-file gateway/tests/data/check_woo_coupons.php`. Never on a live shop.
kind is percent, fixed (off the basket) or fixed_product (off every eligible
piece). They apply in the order fixed_product, percent, fixed. Usage limits per
item and coupons for sale items are not simulated.

For each line, amount is the net line total. Optional quantity defaults to one.
Provide stock by SKU and daily_prices as a map from YYYY-MM-DD to net unit
grosz. Stock is checked across split lines. Insufficient stock blocks the
preview. Missing stock is unverified. Only 30 complete calendar days before
as_of produce lowest_30d. No automatic price history or legal assessment is
inferred from sales.

For a stored catalog, a PLN store owner can PUT one complete snapshot per
store-local calendar day to `/stores/{store_id}/insights/v1/catalog/daily`.
Use 1–500 distinct SKU keys. The net unit price is the day's lowest net offer
in grosz. Stock is the quantity available at capture time.

```json
{"day":"2026-02-01","currency":"PLN","items":{"A":{"net_unit_price":10000,"stock":3}}}
```

Send the same snapshot again to retry. Different data for a saved day returns
409. Invalid input returns 422. Storage failures return 503. Files persist under
AR_WATCH_DIR/catalog by store on the gateway's POSIX volume. Manual imports default to source=daily_low. The optional connector
uses source=snapshot. A daily observation does not establish an intraday low.
When observations are present, lowest_observed_30d is available after 30
complete days and lowest_30d and below_prior_low remain null.

Set `use_catalog` to true on the coupon request and omit inline stock and
daily_prices. The original basket amounts remain the simulation inputs.
Missing campaign-day stock blocks the preview. Only earlier dates contribute
to the price comparison. Missing days leave the prior low unknown.

Read trace for ordered calculations and per-line shares. Rejected coupons appear
in incompatibilities and leave prices unchanged. Invalid inputs or currency
return 422, insufficient permissions 403, inaccessible stores 404.

### Campaign stress test (T07)

PLN store owners can POST to `/stores/{store_id}/insights/v1/campaign-stress?offset=0&limit=10`.
Use exactly two coupon definitions in application order, tax-exclusive grosz
and a whole percentage target. No store orders or settings are changed.

```json
{"as_of":"2026-02-01","coupons":[{"kind":"percent","code":"SAVE","percent":20},{"kind":"percent","code":"MORE","percent":10}],"shipping":{"threshold":20000,"fee":1500},"target_percent":25}
```

The synthetic stress-v1 matrix uses five mixes (0/25/50/75/100% low SKU by
value), threshold offsets of 0, ±1 and ±2 grosz, both coupons, each alone or
neither, and shipping before or after discounts. SKU and category codes are
low and standard. Fixed synthetic costs are 79% and 50% of original line values
respectively, rounded half up. No additional fees are assumed. For the all-low
200 PLN basket, stacking both discounts gives 140 PLN in merchandise against
158 PLN cost. Shipping before discounts gives −18 PLN contribution, after gives
−3 PLN including 15 PLN shipping revenue.

Invalid amounts and duplicate scenarios are removed. Below 100 unique cases
the runner also tries +3 through +9 grosz. Unknown engines require staging.
Complete means rule coverage, not profitability. Check risky, rejections,
untested_rules and removal_reasons. Each page recomputes the same matrix.
Follow next_offset with the same body (limit 1–25). Lowest target_gap_x100
(100 × contribution minus target_percent × revenue) ranks first, then stable
scenario ID. Only elapsed_ms measures runtime. Errors use the coupon preview
access and validation rules.

### How far can you discount?

`POST /stores/{id}/insights/v1/campaign/safe-discount` takes the recorded orders and a target margin and returns, for
the whole shop and for up to 100 products, most ordered first:

- `on_target`: the highest whole percentage at which the baskets with this product still keep the target margin
- `no_new_loss`: the highest percentage at which no order that earns money today falls below zero
- `safe`: the lower of the two, or null when the baskets are below the target already

It applies the discount with the same coupon code as the campaign comparison, on top of what customers paid, and keeps
each order's own delivery, payment and packaging cost. Volume stays the same. Orders that lose money today are counted
in `losing_today`. The console shows the table on the campaign page and copies a limit into the campaign.

The comparison also returns `extra_orders_percent`: how many more orders like these earn the same as before. It is null
when an average order no longer earns anything, because more orders cannot make up for that.

### Largest campaign loss

The campaign stress response includes worst_loss across all pages, ordered by
lowest contribution then scenario ID. It is null without a known negative
contribution. loss_count excludes profitable baskets below the target, counted
separately in positive_below_target. The main list still ranks by target gap.

Omit costs for the original synthetic assumptions. To override them, pass
`"costs":{"low":79,"standard":50,"free_carrier":0,"paid_carrier":0}`.
The SKU fields are whole percentages of original line amounts. Carrier costs
are grosz per basket with and without threshold qualification respectively.
Within an explicit costs object, missing fields are unknown. See missing_costs
for counts of affected cases excluded from ranking.

Inspect basket, goods_costs and current.trace to replay the calculation.
Baseline removes all coupons. The alternative removes the last effective
coupon in input order and recomputes shipping and carrier costs. Changes list each difference.
For T07, 200 PLN less 20% then 10% gives 140 PLN. At 158 PLN cost and free
shipping, removing the second coupon raises contribution from −18 to +2 PLN.
The +20 PLN scenario_effect assumes unchanged volume. No live rules change.

### Local WooCommerce connector

Download the plugin from Settings → Shop connection, or install the folder
commerceflow-ai/woo/agentready-connector, as a standalone
WordPress plugin (PHP 8.1+ and WooCommerce). On a test store, activate it and
open WooCommerce → AgentReady. Use an account with manage_woocommerce
and read_private_shop_orders. Confirm currency, declare the cost source and
enter the pricing plugin or None. Select Connect read-only.

The account that connected can preview lines for up to ten recent orders or
pass the same JSON to a local process using WP-CLI:

```sh
wp agentready preview --user="$OWNER_ID"
```

Only processing, completed and refunded orders appear. A refunded order is not a new sale. Set OWNER_ID to the connecting account ID first. The command returns
internal order ID, quantity, status, SKU, variation ID, line ID, tax-exclusive
line total and line refund in major units, gross order refund (count once per
order), positive historical line COGS when enabled or null for review,
order currency and creation date. Keep currencies separate. This output is
not the v2 contribution CSV. No keys, central uploads, background polling or
order changes are needed. Cost and pricing declarations do not attest to actual
costs or plugin compatibility.

Disconnect to revoke reads. Repeat the command to verify refusal. Reconnect
after confirming settings again. Deactivation also disconnects. Preferences
remain until separately confirmed and erased on the disconnected screen.

### Connector sync (0.7.0)

Nothing leaves the shop until the connecting administrator allows it, separately
for products and for sales.

1. In the console open Settings → Shop connection → Create the code. It is shown
   once and holds the address (AR_PUBLIC_API_URL on the gateway, https only), the
   store number and the key. The gateway stores only the SHA-256 of the key.
2. In WordPress open WooCommerce → AgentReady, paste the code, tick the
   box that allows products and sales, and press Connect. The first products and
   orders leave at once, and the page in the console turns to "connected".

The code is kept in the options of the shop's own database until somebody
disconnects. A shop that does not want this puts AR_CATALOG_URL,
AR_CATALOG_STORE_ID and AR_CATALOG_KEY into wp-config.php or the environment
instead, and allows products and sales one by one. A pasted code goes first.

Every store has its own key. It can write that store's products and sales and
delete its sales. It cannot read anything. Replacing or revoking it works at
once. The gateway checks on every write that the person who created the key still
owns the store. The older AR_CATALOG_OWNER_ID set-up for one store still works.
Publish only `PUT /stores/*/insights/v1/catalog/daily` and
`PUT|DELETE /stores/*/insights/v1/orders` to the internet, over HTTPS.

| Data | When | Fields |
| --- | --- | --- |
| Products | Once per shop day | SKU, name, net price, stock |
| Sales | Hourly, orders of the last 13 months that changed | Order number, date, status, line numbers, SKU, name, quantity, net amount, unit cost, shipping and fees, gross total, refunds |

The gateway refuses unknown fields, so customer names, addresses, e-mails and
notes cannot be stored by mistake. Orders older than 25 months are deleted with the
next batch. "Stop and delete sent sales", disconnecting and deactivating the
plugin ask the gateway to delete all of them. The console can delete them too.

One unusable product does not stop the others. Products without a price are left
out and listed on the plugin screen, up to 5,000 products are sent. Products
without a simple SKU are sent as woo-id-<number> with their name. Stock is empty
when the shop does not track it or accepts backorders. Variations that share the
parent's stock each show the whole amount.

Cancelled, unpaid, failed and trashed orders are removed from the gateway. A
refused batch is halved until the refused order is alone, then the rest goes
through. Refunds without products and fully refunded orders are listed separately
and never guessed. A permanently deleted order stays until it is 25 months old.

WP-Cron needs site traffic or an external cron runner. "Send now" on the plugin
screen or `wp cron event run agentready_connector_sync` sends at once. Products:
three attempts per day with the same payload, the first snapshot of a day counts.

`POST /stores/<id>/insights/v1/orders/report` runs the CSV calculation over the
stored orders (latest 500 in the chosen days) with the saved costs.
`POST /stores/<id>/insights/v1/campaign/compare` applies up to two coupons, or two
free shipping thresholds, to recorded orders. Refunds shrink with the campaign
price of the returned item. The campaign screen uses this and calculates nothing
itself.
`POST /stores/<id>/insights/v1/catalog/check` compares campaign prices with the
lowest price seen in up to 30 earlier daily snapshots and stock with units sold.
A daily snapshot can miss a lower price within the day. Neither is legal advice.

Measured on WooCommerce 11.4.0 (test shop, 2 CPUs): 5,000 products and 705 orders
took 4.3 seconds and 130 MB.

### Saved costs

`GET|PUT /stores/<id>/costs` keeps delivery, packaging and payment cost per order
and the net cost of each product, for owners only. A cost that WooCommerce recorded
at the time of sale is used first. The first cost saved for a product covers all
earlier sales. A changed cost counts from the day it is entered, so earlier profit
stays the same. A cost entered today can be corrected today, and correct_past=true
replaces all earlier costs of the product. The screen also accepts two spreadsheet
columns, SKU and cost.

### HTTPS address

The connector sends only to a public HTTPS address.

**On a server with a domain.** Point the domain's DNS record to the server, open
ports 80 and 443, set `AR_DOMAIN=app.example.com` in .env and run `make https`.
Caddy gets and renews the certificate. The console and the connector use the same
address. From the gateway only `PUT|DELETE /stores/<id>/insights/v1/orders` and
`/insights/v1/catalog/daily` with a store key are reachable, everything else goes to
the console. With `AR_DOMAIN=localhost` the same set-up runs on your own computer
with a certificate that only this computer trusts.

**For a test from your own computer.** `make tunnel` prints a temporary
https://….trycloudflare.com address for wp-config.php. Only connector requests
pass, never the console. The traffic goes through Cloudflare and the address
changes on every start, so use it with test shops only. `make tunnel-stop` ends it.

### Backups

`make https` also starts a backup service. It saves the three databases and the store
data every night at 02:30 UTC, encrypted with restic, and once a week restores the
newest backup into temporary databases to prove that it works. `make backup` makes
one at any time.

**Keep BACKUP_PASSWORD outside the server**, for example in a password manager.
`make env` creates it in .env. Without it nobody can open a backup, and .env itself
is not part of the backup.

By default backups are in ./backups, on the same disk. That helps against mistakes,
not against a lost server. For a second place set an S3 bucket in .env, at any
provider with S3 storage, then run `make https` again:

```sh
BACKUP_REPOSITORY=s3:https://<storage address>/<bucket>
BACKUP_S3_KEY_ID=
BACKUP_S3_SECRET=
BACKUP_PING_URL=      # optional: a monitor such as healthchecks.io that warns when a backup is missing
```

| Command | What it does |
| --- | --- |
| `make backup-list` | Shows the backups and their IDs |
| `make backup-verify` | Restores the newest one into temporary databases. Live data stays |
| `make restore` | Replaces everything with the newest backup. Asks first, and saves the present state as before-restore |
| `make restore ID=1a2b3c4d` | The same with an older backup |

To move to a new server: clone the repository, run `make env`, put the old
BACKUP_PASSWORD and AR_DOMAIN into .env, copy the backups folder or set the S3
values, run `make restore`. Store keys keep working. Everyone keeps their password.

Kept: every backup of the last two days, then one a day for a week and one a week
for four weeks. Data deleted in the product is therefore gone from the backups after
about a month; before-restore copies go after 30 days. Say so in the privacy notice.
A failed run retries every 30 minutes, `docker compose ps` shows the service as
unhealthy after 26 hours without a backup. `docker compose down -v` deletes the live
data, not ./backups.

### Trying a model

`make ai-key` fills in these settings. By hand, in .env, never in the repository or a chat:

| Provider | LLM_PROVIDER | LLM_MODEL | Key |
| --- | --- | --- | --- |
| OpenAI | openai | gpt-6-luna | OPENAI_API_KEY |
| Anthropic | anthropic | claude-haiku-5-5 | ANTHROPIC_API_KEY |
| Mistral | openai, with OPENAI_BASE_URL=https://api.mistral.ai/v1 | mistral-small-2603 | OPENAI_API_KEY (the Mistral key) |

LLM_EFFORT (low, medium, high) sets how long the model thinks. Longer costs more.

`make ai-check` sends ten invented support messages in four languages, shows what
leaves the server, the drafts, the share of right topics, the answer time and, with
LLM_PRICE_IN_PER_MTOK and LLM_PRICE_OUT_PER_MTOK set, the cost. It fails when
personal data was sent or nothing was answered. `docker compose up -d` then uses the
model for real tickets. The request formats follow the provider documentation of
23 December 2026. The changed requests have not been sent to a real provider yet:
run `make ai-check` first.

### Sync checkpoint and T08

With WOO_BASE_URL configured for the same store, run
`python -m commerceflow.cli sync --status --cursor .platform/sync/orders`
from the repository root in the platform Python environment. This only reads
the cursor. It reports the UTC start of the last successful polling window,
not the completion time or newest order date. A missing cursor reports none.
Invalid, future or wrong-store checkpoints fail without advancing. On failure,
restore connectivity and retry with the same cursor. Never advance it manually.

Run `python -m pytest tests/test_ingest.py -k t08 -s` from commerceflow-ai
after platform setup. Three synthetic pages share a modification timestamp.
Page two exhausts three retries, leaving 2026-01-01T00:00:00+00:00 intact.
Replay starts five minutes earlier, deduplicates a signed webhook and preserves
a newer order. A later missing page count leaves the new cursor intact.
Both sources yield 10 lines, 5 orders, PLN 75 shipping and PLN 450 contribution
after one PLN 10 refund. The API side counts the refund from the raw fixture,
not a persisted refund ledger. Synthetic goods cost is PLN 20 per unit.
The test uses in-memory storage and does not connect to a merchant.

### Private scenario API (T09)

Local browser → authenticated owner gateway → local discount summary.
Only a permitted store with an explicit send_now request can also use
gateway → private scenario-api → validated summary. No uploads are queued.

GET /stores/1/v1/scenarios lists permitted fields and the store grant before
any upload. POST to the same route with a fresh UUID for each new run.
Replace 1 with the selected PLN store ID. Amounts are tax-exclusive grosz per
line, already extended for quantity. The example uses no private transfer.

```json
{"run_id":"21d7406a-83e1-407a-bce1-7f69164a0308","rules":"discount-v1","currency":"PLN","lines":[{"quantity":2,"amount":20000}],"discount_percent":20,"send_now":false}
```

Preview validates inputs. PrivateBasket adds the authorized store ID and
omits send_now, optional line name and email. Unknown fields fail closed.
Summary returns scenario_id (SHA-256 of the normalized request), subtotal
20000, discounted_subtotal 16000, recommendation check_costs_before_launch
and unsupported fields shipping, costs and returns. Gateway adds mode,
attempts and transfer_fields. Invalid input returns 422, insufficient role
403, invisible store 404 and conflicting private run 409.

The optional Compose profile scenarios publishes no host port. Use one worker
on a trusted private network. Configure both containers with the same dedicated
AR_SCENARIO_KEY (at least 32 random alphanumeric characters) and comma-separated
AR_SCENARIO_STORES IDs. Default deny. Apply grant changes by recreating both
containers. This is separate from the WordPress reader grant. Removing a
store blocks subsequent transfers. Restoring it does not replay requests.
Private results are deduplicated by store and run in memory for one hour or
until restart (4096 entries). No durable jobs. Two attempts maximum, three
seconds each. Failure returns the local summary. No store mutations.

### Pilot isolation (T10)

deploy/pilots.yaml is a standalone deployment plan, not an overlay on the
demo. No ports are published. Use a fresh project, dedicated gateway database,
pilot KnowledgeCore endpoint and distinct tenant names. Never point the pilot
at seeded data. Supply unique credentials from a secret store. The pilot keys
must differ and have at least 32 characters. Do not configure default commerce
credentials alongside pilot keys.

| Store | Organization / tenant | CommerceFlow | Database and job queue | Volume | Network |
| --- | --- | --- | --- | --- | --- |
| A | A / pilot-a | pilot-a-api, pilot-a-worker | pilot_a on pilot-a-db | data-a | a |
| B | B / pilot-b | pilot-b-api, pilot-b-worker | pilot_b on pilot-b-db | data-b | b |

These are planned bindings, not a record of provisioned databases. Before
startup obtain approval for separate non-admin roles, databases and schema
migrations. Bind each store to its corresponding commerceflow_instance and
knowledge_tenant. Membership covers the whole organization, so unrelated
pilots must have separate organizations. Workers only consume their local
Postgres queues. Knowledge requests use the gateway tenant binding.

| Request | Owner | Support | Nonmember | Logged out |
| --- | --- | --- | --- | --- |
| Own policy question | 200 | 200 | 404 | 401 |
| Orders, activity, report, automation | 200 | 403 | 404 | 401 |
| Another store's report ID under own store | 404 | 403 | 404 | 401 |

The mocked gateway test test_t10_pilot_matrix uses order 42 with amounts 100
and 200 and policies of 14 and 30 days. Repeat against both provisioned stores
before onboarding. Confirm independent worker jobs, switch stores, revoke
membership and retry downloads with the old session. Responses use private,
no-store. Previously downloaded files cannot be revoked. If data crosses
stores, stop pilot access, isolate the affected worker and repeat the matrix
after correcting bindings. Retain the volumes for investigation.

### T11 isolated checkout rehearsal

From commerceflow-ai with Playwright and Chromium available, run
`PYTHONPATH=src python -m commerceflow.qa.staging`. Set SHOPPER_CHROMIUM
to a local Chromium executable when needed. Run the boundary tests with
`python -m pytest tests/qa/test_storefront.py -k t11`.

This separate rehearsal uses only the bundled Polish fixture, an offline
browser context and an in-memory five-minute local-qa permit. Exactly one
navigation is fulfilled from disk. No live URL input is accepted. Closing
the context discards the synthetic cart before checkout. No address is needed.
The JSON record includes browser version, fixture digest and scope gaps.
The existing synthetic shopper still exercises its own simulated confirmation.

T11 local record: Chromium 159.0.8154.6, fixture SHA-256
181f3d752e8e3edfd4e56ad78ec72aad147561ac68ac6bf44c902c7b1a6148cf.
Cart created, no submission, eight tests passed. Payment, email, warehouse,
shipping and order export integrations are absent in the fixture.

Merchant staging remains unverified. Before a separate merchant run require
written host, operator, scenario and time limits, verified isolation, a backup,
synthetic products and addresses, and disabled external integrations. Inspect
payment, mail, shipment and warehouse logs before and after the test. Stay
offline if any dependency cannot be isolated.

### T26 offline cart comparison

T26–T28 deliberately use sequential=true for the legacy shipping experiment.

From commerceflow-ai with the platform packages and Chromium installed, run
`python -m commerceflow.qa.compare > result.json` in a writable directory.
Set SHOPPER_CHROMIUM to the browser executable if needed. The run writes
cart-totals.png for the repeated case. No merchant site is contacted.

Select one unit of V20000, V20001 or V20002, apply SAVE then MORE and select
the delivery region. The simulator checks the 200 PLN free-shipping threshold
before discounts in these three cases. The fixture checks after discounts.
Expected and observed net amounts in PLN were 144.00/159.00, 144.01/159.01
and 144.02/159.02 respectively. All three first diverged at delivery.
V20002 reproduced on retry. The other seven cases matched. JSON amounts
are in grosz. This controlled difference does not establish a merchant defect.

### T27 shipping rule replay

Run `python -m pytest tests/qa/test_storefront.py -k shipping_basis_replay` from
commerceflow-ai with the T26 environment. Only the offline cart's PL delivery
rule changes in a temporary copy. It compares the 200 PLN threshold against
the original price instead of discounted goods. Each column uses fresh browser
contexts and the same ten simulator expectations. All amounts are net PLN.

| Variant | Expected basis | Expected | Original | Trial | Restored |
| --- | --- | ---: | ---: | ---: | ---: |
| V20002 | before | 144.02 | 159.02 | 144.02 | 159.02 |
| V20001 | before | 144.01 | 159.01 | 144.01 | 159.01 |
| V20000 | before | 144.00 | 159.00 | 144.00 | 159.00 |
| V20002 | after | 159.02 | 159.02 | 144.02 | 159.02 |
| V20001 | after | 159.01 | 159.01 | 144.01 | 159.01 |
| V20000 | after | 159.00 | 159.00 | 144.00 | 159.00 |
| V19999 | after | 158.99 | 158.99 | 158.99 | 158.99 |
| V19999 | before | 158.99 | 158.99 | 158.99 | 158.99 |
| V19998 | before | 158.98 | 158.98 | 158.98 | 158.98 |
| V19998 | after | 158.98 | 158.98 | 158.98 | 158.98 |

At fixed modeled cost of 158.02 PLN, target V20002 (before) contribution
fell from +1.00 to -14.00 PLN. Three discrepancies closed and three opened.
These are alternative policies for five baskets. Confirm the merchant's
promised threshold basis before recommending any change. No live savings
or actual WooCommerce behavior were measured.

### What leaves with a support ticket

Remote ticket drafting sends the message without personal parts. Contacts,
account and card numbers, links, streets, postcodes with a town and names are
replaced (commerceflow/llm/mask.py), plus the name, address and contacts of the
customer on the linked order. A message that still looks personal stays on the
server and gets a rule-based draft. LLM_TICKET_TEXT=labels sends only language,
topic and priority instead. On 893 generated messages with sentences the rules had
not seen, 1 name and no address, phone number or e-mail remained. The data is
synthetic: names typed in lower case by someone without a linked order and lone
town names can remain, so a processing agreement is still needed. A linked
order's last recorded status is added locally for human review.

### WooCommerce parity follow-up

1. Done on a local WooCommerce 11.4.0 test shop: coupon and VAT rules, partial refunds, cancellations and COGS.
2. Repeat with a copy of the pilot store, including its own pricing and shipping plugins.
3. Check custom campaign filters against the pilot CSV.
4. Validate the connector on an authorized PLN store.
5. Check CI for the merged revision.
6. Before external inference, check masking on real messages, processing terms, per-store limits and template fallback. Compare 100 identical Polish and Turkish prompts with measured costs. Keep local inference optional and arithmetic deterministic.

## Security limits

- Sign-in: 5 wrong passwords for one person from one address, 30 from one address, 50 for one account, each in 15 minutes.
  The counters are in the database, so they hold for several gateway processes and survive a restart.
  The address comes from Caddy. Without Caddy (this computer only) everybody shares one address.
- At most four passwords are checked at once. More requests wait two seconds and then get "The platform is busy".
- A request may have 6 MB. Caddy allows the store plugin 5 MB.
- An e-mail address that belongs to another company here cannot be added to a team. Whoever opened that account might know
  its password.
- Every page has a Content Security Policy with a new nonce, so foreign scripts do not run.
- A store key can send orders and prices of its own store and delete that store's received orders. It reads nothing.
- `make up` and `make demo` first check that Docker runs and that iCloud has not moved project files away.

`gateway/tests/test_security.py` repeats the attacks that worked before 24 December 2026.
