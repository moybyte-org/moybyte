# TJpgDec

`tjpgd.c` and `tjpgd.h` are ChaN's TJpgDec R0.03, the archive
<https://elm-chan.org/fsw/tjpgd/arc/tjpgd3.zip>'s own with its line ends as LF:

| file | SHA-256 |
|---|---|
| `tjpgd3.zip` | `052fe3efbc9a8be29f31597ad009c5b51a4f6905878eb28569e0ab3d46d0c013` |
| `tjpgd.c` | `2e639069ff0e473996476c3cc4f23f6c00d29d68ccb511df8b4fdeb2001ae680` |
| `tjpgd.h` | `f749c560edb1777be79d904b5829b61859abbb7ad08dcd768432f952c65e6575` |

Its licence is in the head of both: any use, with that notice kept in the
source. `tjpgdcnf.h`, its settings, is ours. `moy_uitree_jpeg.c` compiles it
and is its only caller: what a file may be is settled there before it runs.
