// What an image's own header says of the chip it runs on (ESP-IDF's
// esp_image_header_t), checked before a byte is written.
//
// An ESP32-P4 before v3.0 and one from v3.0 on share no image: the wrong one
// does not start, and the bootloader that would say so is the wrong one too.
// So the page refuses it here, as esptool does over a cable. The other chips'
// images run on every revision sold.

const P4 = 18;                          // the header's chip id
const v = (r) => "v" + Math.floor(r / 100) + "." + (r % 100);

// "" where `bytes` (an image from its first byte) runs on a chip of revision
// `rev` (major * 100 + minor), else why not.
export function wrongRevision(bytes, rev) {
  if (bytes.length < 24 || bytes[0] !== 0xe9) return "";
  const at = (i) => bytes[i] | (bytes[i + 1] << 8);
  if (at(12) !== P4 || !Number.isInteger(rev)) return "";
  const min = at(15), max = at(17);
  if (rev >= min && (max === 0xffff || rev <= max)) return "";
  return "this board's ESP32-P4 is revision " + v(rev) + ", and that image is for " +
    v(min) + " to " + v(max) + ". Moybyte " + (rev >= 300 ? "has no build for the newer chip here yet"
      : "for this chip is another build") + ". Nothing was written";
}
