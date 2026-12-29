#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "config_store.h"
#include "esp_mac.h"
#include "legacy_setup.h"

static struct { char key[24], value[160]; } entries[24];
static int writes, fail_write;
static const char *bad_read;
static bool mac_ok = true;
static int find(const char *key) {
    for (int i = 0; i < 24; ++i) if (!strcmp(entries[i].key, key)) return i;
    return -1;
}
static void put(const char *key, const char *value) {
    int i = find(key);
    if (i < 0) for (i = 0; i < 24 && entries[i].key[0]; ++i) {}
    assert(i < 24);
    snprintf(entries[i].key, sizeof(entries[i].key), "%s", key);
    snprintf(entries[i].value, sizeof(entries[i].value), "%s", value);
}
config_key_lookup_t config_key_lookup(const char *key) {
    if (bad_read && !strcmp(key, bad_read)) return CONFIG_KEY_LOOKUP_ERROR;
    return find(key) < 0 ? CONFIG_KEY_NOT_FOUND : CONFIG_KEY_FOUND;
}
bool config_get_str(const char *key, char *out, size_t cap) {
    int i = find(key);
    if (config_key_lookup(key) != CONFIG_KEY_FOUND || strlen(entries[i].value) >= cap) return false;
    strcpy(out, entries[i].value);
    return true;
}
bool config_set_str(const char *key, const char *value) {
    if (++writes == fail_write) return false;
    put(key, value);
    return true;
}
bool config_erase_key(const char *key) {
    if (++writes == fail_write) return false;
    int i = find(key);
    if (i >= 0) memset(&entries[i], 0, sizeof(entries[i]));
    return true;
}
bool config_setup_complete(void) {
    char value[2];
    return config_get_str("setup_complete", value, sizeof(value)) && !strcmp(value, "1");
}
bool config_get_token_pair(char *a, size_t ac, char *r, size_t rc) {
    return config_get_str("access_token", a, ac) && config_get_str("refresh_token", r, rc);
}
esp_err_t esp_read_mac(uint8_t *out, int type) {
    assert(type == ESP_MAC_WIFI_STA);
    const uint8_t mac[6] = {0x7c, 0x0c, 0x5f, 0x48, 0x9e, 0xcc};
    memcpy(out, mac, sizeof(mac));
    return mac_ok ? ESP_OK : ESP_FAIL;
}
static void reset(void) {
    memset(entries, 0, sizeof(entries));
    writes = fail_write = 0;
    bad_read = NULL; mac_ok = true;
}
static void old_setup(void) {
    reset();
    put("setup_complete", "1"); put("ssid", "test-wifi");
    put("access_token", "test-access"); put("refresh_token", "test-refresh");
    put("password", "test-password");
}
static void preserved(void) {
    assert(!strcmp(entries[find("password")].value, "test-password"));
    assert(!strcmp(entries[find("access_token")].value, "test-access"));
    assert(!strcmp(entries[find("refresh_token")].value, "test-refresh"));
}
int main(void) {
    reset(); assert(legacy_setup_migrate()); assert(!writes);
    old_setup(); assert(legacy_setup_migrate()); preserved();
    assert(!strcmp(entries[find("node_id")].value, "homelink-489ecc"));
    assert(find("mg_proof_k") < 0);
    writes = 0; assert(legacy_setup_migrate()); assert(!writes);
    /* Every interrupted write is retried before credentials are used. */
    for (int fail = 1; fail <= 1; ++fail) {
        old_setup(); fail_write = fail;
        assert(!legacy_setup_migrate()); preserved();
        fail_write = writes = 0;
        assert(legacy_setup_migrate()); preserved();
        assert(find("node_id") >= 0 && find("mg_proof_k") < 0);
    }
    const char *guards[] = {"owner_reset", "owner_wipe", "rp_open", "tok_update", "setup_staged", "setup_wifi"};
    for (size_t i = 0; i < sizeof(guards) / sizeof(*guards); ++i) {
        old_setup(); put(guards[i], "1");
        assert(legacy_setup_migrate()); assert(!writes);
        old_setup(); bad_read = guards[i];
        assert(!legacy_setup_migrate()); assert(!writes);
    }
    const char *reads[] = {"node_id", "mg_proof_k", "access_token", "refresh_token", "ssid"};
    for (size_t i = 0; i < sizeof(reads) / sizeof(*reads); ++i) {
        old_setup(); bad_read = reads[i];
        assert(!legacy_setup_migrate()); assert(!writes);
    }
    old_setup(); put("node_id", "gadget-489ecc"); assert(legacy_setup_migrate()); assert(!writes);
    old_setup(); put("mg_proof_k", "existing"); assert(legacy_setup_migrate()); assert(!writes);
    old_setup(); mac_ok = false; assert(!legacy_setup_migrate()); assert(!writes);
    puts("Legacy pairing migration and interrupted writes passed");
    return 0;
}
