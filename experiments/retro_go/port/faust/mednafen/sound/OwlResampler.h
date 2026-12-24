// The DSP's samples as they are: no resampler, the frontend does that.
#ifndef FAUST_OWL_H
#define FAUST_OWL_H
struct OwlBuffer { struct P { int32 f; }; P buf[1024]; P *BufPudding() { return buf; } void ResampleSkipped(int32) {} void StateAction(...) {} };
#endif
