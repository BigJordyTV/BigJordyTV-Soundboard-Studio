#include "echo_engine.hpp"
#include <cassert>
#include <iostream>

int main(){
    EchoEngine e;
    EchoSettings s; s.enabled=true;s.wet=100;s.delay=50;s.feedback=50;
    std::vector<int16_t> audio(1602,0);audio[0]=20000;
    assert(e.process(audio.data(),801,16,2,8000,s));
    assert(audio[0]==10000 && audio[1]==0);
    assert(audio[800]==10000 && audio[801]==0); // 50ms at 8kHz stereo
    assert(audio[1600]==5000 && audio[1601]==0); // decaying feedback
    s.enabled=false;int16_t raw[2]={-32768,32767};
    assert(e.process(raw,2,16,1,44100,s));
    assert(raw[0]==-32768&&raw[1]==32767);
    s.enabled=true;s.wet=0;assert(e.process(raw,2,16,1,44100,s));
    assert(raw[0]==-32768&&raw[1]==32767);
    assert(!e.process(raw,2,24,1,44100,s));
    auto u=EchoSettings::unpack(1u|(33u<<1)|(750u<<8)|(90u<<18));
    assert(u.enabled&&u.wet==33&&u.delay==750&&u.feedback==80);
    std::cout<<"Echo engine: impulse, stereo separation, decay, bypass, unsupported format, settings OK\n";
}
