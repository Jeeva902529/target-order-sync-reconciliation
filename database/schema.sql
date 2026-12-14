-- Example multi-tenant database structure (no client data)
-- Create one database per store matching `stores.json` (e.g., `store_alpha_home`).

CREATE DATABASE IF NOT EXISTS `store_alpha_home`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_general_ci;

USE `store_alpha_home`;

DROP TABLE IF EXISTS `vend_orders`;
CREATE TABLE `vend_orders` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `orderid` varchar(100) NOT NULL,
  `MarketPlace` varchar(50) NOT NULL,
  `PaymentStatus` varchar(50) NOT NULL,
  `order_date` datetime DEFAULT NULL,
  `updated_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_mp_status_order` (`MarketPlace`, `PaymentStatus`, `orderid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
