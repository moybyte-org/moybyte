// moy_pin_write and moy_pin_read over the handle "pins" (docs/moy_cart_api.md,
// Pins), for the two targets of a compiled cart: moybyte/cart.h's wasm module
// and sdk/src/moycart.c's native one, each defining MOYBYTE_PINS_OPEN, _SET
// and _GET first. Not a header a cart includes.

__attribute__((weak)) int32_t moybyte_pins_h;

// "gpio<n>" into s, then "=<v>" where v is 0 or 1: its length, 0 for no pin.
__attribute__((weak)) uint32_t moybyte_pin_word(char s[12], int32_t n, int32_t v) {
    if (n < 0 || n > 99) {
        return 0;
    }
    uint32_t k = 0;
    s[k++] = 'g';
    s[k++] = 'p';
    s[k++] = 'i';
    s[k++] = 'o';
    if (n > 9) {
        s[k++] = (char)('0' + n / 10);
    }
    s[k++] = (char)('0' + n % 10);
    if (v >= 0) {
        s[k++] = '=';
        s[k++] = (char)('0' + v);
    }
    s[k] = 0;
    return k;
}

__attribute__((weak)) int32_t moybyte_pins(void) {
    if (moybyte_pins_h <= 0) {
        moybyte_pins_h = MOYBYTE_PINS_OPEN();
    }
    return moybyte_pins_h;
}

__attribute__((weak)) int32_t moy_pin_write(int32_t n, int32_t v) {
    char s[12];
    uint32_t k = moybyte_pin_word(s, n, v != 0);
    return k && moybyte_pins() > 0 && MOYBYTE_PINS_SET(moybyte_pins_h, s, k) == 0;
}

__attribute__((weak)) int32_t moy_pin_read(int32_t n) {
    char s[12];
    int32_t v = 0;
    uint32_t k = moybyte_pin_word(s, n, -1);
    return k && moybyte_pins() > 0 && MOYBYTE_PINS_GET(moybyte_pins_h, s, k, &v) >= 0 ? v : -1;
}
