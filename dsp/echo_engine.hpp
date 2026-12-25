#pragma once
#include <algorithm>
#include <cstdint>
#include <vector>
#include <cmath>

struct EchoSettings {
    bool enabled=false;
    int wet=30, delay=280, feedback=35;
    static EchoSettings unpack(uint32_t word) {
        EchoSettings c;
        c.enabled = (word & 1u)!=0;
        c.wet=std::clamp(int((word>>1)&127u),0,100);
        c.delay=std::clamp(int((word>>8)&1023u),50,1000);
        c.feedback=std::clamp(int((word>>18)&127u),0,80);
        return c;
    }
};

class EchoEngine {
    std::vector<float> line;
    size_t cursor=0;
    int rate=0, channels=0, delay=0;
    bool was_enabled=false;
    static float saturate(float v) {return std::clamp(v,-32768.0f,32767.0f);}
public:
    void reset() {line.clear();cursor=0;rate=channels=delay=0;was_enabled=false;}
    bool process(int16_t *pcm, int frames, int bps, int ch, int sr, EchoSettings c) {
        if (!pcm || frames<=0 || bps!=16 || ch<1 || ch>8 || sr<8000 || sr>192000) {
            reset();return false;
        }
        if (!c.enabled || c.wet<=0) {
            if (was_enabled) reset();
            return true; // bit-identical bypass
        }
        if (!was_enabled || rate!=sr || channels!=ch || delay!=c.delay) {
            size_t d=std::max<size_t>(1,(size_t(sr)*size_t(c.delay))/1000);
            line.assign(d*size_t(ch),0.0f);
            cursor=0;rate=sr;channels=ch;delay=c.delay;was_enabled=true;
        }
        const float wet=float(c.wet)/100.0f, feedback=float(c.feedback)/100.0f;
        const size_t count=size_t(frames)*size_t(ch);
        for(size_t i=0;i<count;++i) {
            const float dry=pcm[i], delayed=line[cursor];
            // Convex output mix and saturated feedback keep output and loop bounded.
            line[cursor]=saturate(dry+feedback*delayed);
            const float value=saturate((1.0f-wet*0.5f)*dry+wet*0.5f*delayed);
            pcm[i]=int16_t(std::lround(value));
            if(++cursor==line.size())cursor=0;
        }
        return true;
    }
};
