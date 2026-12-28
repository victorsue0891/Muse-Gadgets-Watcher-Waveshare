#pragma once
#include <stdbool.h>

/* Upgrade this project's pre-node-id Wi-Fi pairing in place. False keeps
 * radios stopped so a storage failure cannot turn an upgrade into an unpair. */
bool legacy_setup_migrate(void);
