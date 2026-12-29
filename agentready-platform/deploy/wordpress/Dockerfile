# The local example shop of `make wordpress`: WordPress, WP-CLI and WooCommerce in fixed versions.
FROM wordpress@sha256:5514072bf6fadd563e98959724880fbc0afb99455a8644e878d373aabf7706d5
ADD --checksum=sha256:ce34ddd838f7351d6759068d09793f26755463b4a4610a5a5c0a97b68220d85c --chmod=644 \
    https://github.com/wp-cli/wp-cli/releases/download/v2.12.0/wp-cli-2.12.0.phar /opt/shop/wp-cli.phar
ADD --checksum=sha256:dad854e155fc21e2569d42d810d695174c3e58448ab896a461c33c02de931ee5 --chmod=644 \
    https://github.com/woocommerce/woocommerce/releases/download/11.4.0/woocommerce.zip /opt/shop/woocommerce.zip
COPY --chmod=755 deploy/wordpress/wp /usr/local/bin/wp
COPY --chmod=755 deploy/wordpress/install.sh /usr/local/bin/shop-install
COPY deploy/wordpress/setup.php /opt/shop/setup.php
COPY deploy/wordpress/images /opt/shop/images
# Some Docker versions keep downloaded files, or the folder they made for them, for root only. The shop runs as www-data.
RUN chmod -R a+rX /opt/shop
USER www-data
RUN wp cli version && test -r /opt/shop/woocommerce.zip && test -r /opt/shop/setup.php && test -r /opt/shop/images/mug.png
USER root
