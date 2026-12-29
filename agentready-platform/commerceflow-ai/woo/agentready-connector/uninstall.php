<?php
/** Deleting the plugin leaves nothing of it in the database of the shop. Orders and products are never touched. */

defined( 'WP_UNINSTALL_PLUGIN' ) || exit;

foreach ( array( 'settings', 'catalog_state', 'order_state', 'code' ) as $agentready_connector_name ) {
    delete_option( 'agentready_connector_' . $agentready_connector_name );
}
delete_transient( 'agentready_connector_notice' );
delete_transient( 'agentready_connector_summary' );
wp_unschedule_hook( 'agentready_connector_sync' );
