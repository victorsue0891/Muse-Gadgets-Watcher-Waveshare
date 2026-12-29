#include "legacy_setup.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "config_store.h"
#include "esp_mac.h"
#define TOKEN_CAP 4096

bool legacy_setup_migrate(void)
{
    if (!config_setup_complete()) return true;
    config_key_lookup_t node_entry = config_key_lookup("node_id");
    config_key_lookup_t key = config_key_lookup("mg_proof_k");
    if (node_entry == CONFIG_KEY_LOOKUP_ERROR || key == CONFIG_KEY_LOOKUP_ERROR) return false;
    if (node_entry != CONFIG_KEY_NOT_FOUND || key != CONFIG_KEY_NOT_FOUND) return true;
    /* Only the old project's completed Wi-Fi setup qualifies. Never repair
     * a reset, a staged setup, a token-only setup, or a journal in flight. */
    const char *guards[] = {"owner_reset", "owner_wipe", "rp_open", "tok_update", "setup_staged", "setup_wifi"};
    for (size_t i = 0; i < sizeof(guards) / sizeof(*guards); ++i) {
        config_key_lookup_t found = config_key_lookup(guards[i]);
        if (found == CONFIG_KEY_LOOKUP_ERROR) return false;
        if (found != CONFIG_KEY_NOT_FOUND) return true;
    }
    char ssid[33];
    config_key_lookup_t network = config_key_lookup("ssid");
    if (network == CONFIG_KEY_LOOKUP_ERROR) return false;
    if (network == CONFIG_KEY_NOT_FOUND) return true;
    if (!config_get_str("ssid", ssid, sizeof(ssid))) return false;
    if (!ssid[0]) return true;
    char *tokens = calloc(2, TOKEN_CAP);
    if (!tokens) return false;
    bool ok = config_get_token_pair(tokens, TOKEN_CAP, tokens + TOKEN_CAP, TOKEN_CAP)
              && tokens[0] && tokens[TOKEN_CAP];
    uint8_t mac[6];
    char node[32] = {0};
    if (ok) ok = esp_read_mac(mac, ESP_MAC_WIFI_STA) == ESP_OK;
    if (ok) {
        /* This is the exact identity used by the original firmware, not the
         * new SDK's gadget- prefix. Keep the token's issuing identity. */
        snprintf(node, sizeof(node), "homelink-%02x%02x%02x", mac[3], mac[4], mac[5]);
        /* One NVS commit: a cut leaves either the old record, retried next
         * boot, or the complete ID. Tokens and all auth keys stay unchanged.
         * This migration is compiled only for these two Wi-Fi profiles;
         * BLE-audio profiles retain upstream's proof-key requirements. */
        ok = config_set_str("node_id", node);
    }
    volatile char *wipe = tokens;
    for (size_t i = 0; i < 2 * TOKEN_CAP; ++i) wipe[i] = 0;
    free(tokens);
    return ok;
}
