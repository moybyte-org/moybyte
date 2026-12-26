// TJpgDec's settings (moy_uitree_jpeg.c, which compiles it): its three bytes a pixel, its scaling,
// its clip table and its fast Huffman tables, 6 KB of the work area while a picture is decoded.
#define JD_SZBUF 512
#define JD_FORMAT 0
#define JD_USE_SCALE 1
#define JD_TBLCLIP 1
#define JD_FASTDECODE 2
