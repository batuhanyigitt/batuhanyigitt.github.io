#!/bin/sh
# Installs WordPress and WooCommerce into the empty example shop. Running it again changes nothing that is there.
set -eu
if ! wp core is-installed 2> /dev/null; then
  printf '%s\n' "$SHOP_ADMIN_PASSWORD" | wp core install --url="$SHOP_URL" --title="Oakline Home" --admin_user=admin \
    --admin_email=admin@oakline.example --skip-email --prompt=admin_password > /dev/null
fi
# Somebody may have filled in WordPress's own set-up page first, with another name.
wp user get admin --field=ID > /dev/null 2>&1 ||
  wp user create admin shop-admin@oakline.example --role=administrator --porcelain > /dev/null
wp user update admin --user_pass="$SHOP_ADMIN_PASSWORD" --skip-email > /dev/null
wp plugin is-active woocommerce || wp plugin install "${SHOP_FILES:-/opt/shop}/woocommerce.zip" --activate
wp rewrite structure '/%postname%/' > /dev/null
