#pragma once
#include <AFPMobileMessaging.h>
#include <math.h>
namespace mobile_radar {
using namespace afp::mobilemsg;
// Display-only 5-minute history; gaps and source changes never imply movement.
struct Point {Position fix;uint64_t at=0;bool join=false;};
class Trail {
 public:
  size_t count() const {return count_;}
  const Point& at(size_t i) const {return points_[i];}
  void clear(){count_=0;broken_=true;}
  void gap(){broken_=true;}
  bool prune(uint64_t now){
    size_t n=0;while(n<count_&&now-points_[n].at>300000)++n;
    if(!n)return false;
    for(size_t i=n;i<count_;++i)points_[i-n]=points_[i];
    count_-=n;if(count_)points_[0].join=false;else broken_=true;return true;
  }
  bool add(const Position& p,uint64_t now){
    const bool changed=prune(now);
    if(fixState(p)!=FixState::Fresh){gap();return changed;}
    if(count_&&p.simulated!=points_[count_-1].fix.simulated)clear();
    if(count_&&!broken_){
      const auto& last=points_[count_-1];
      if(now-last.at>90000)broken_=true;
      else if(relativePosition(last.fix,p).distanceM<5)return changed;
    }
    if(count_==60){for(size_t i=1;i<count_;++i)points_[i-1]=points_[i];--count_;points_[0].join=false;}
    points_[count_].fix=p;points_[count_].at=now;points_[count_].join=count_&&!broken_;++count_;broken_=false;return true;
  }
 private:
  Point points_[60];size_t count_=0;bool broken_=true;
};
struct Pixel {int x=0,y=0;bool valid=false;};
inline Pixel project(const Position& own,const Position& p,double scale,int rad){
  const Relative r=relativePosition(own,p);Pixel q;
  if(!r.valid||r.distanceM>scale||scale<=0)return q;
  const double a=r.bearingDeg*3.141592653589793/180;
  q.x=int(lround(sin(a)*r.distanceM/scale*rad));q.y=-int(lround(cos(a)*r.distanceM/scale*rad));q.valid=true;return q;
}
// The current peer distance alone determines the radius. Trails are clipped at
// render time, never allowed to pin the view to an old distant position.
enum class ScaleChange : uint8_t { None, Initial, Expand, Shrink };
constexpr uint32_t kMinRadius = 10;
constexpr uint64_t kShareIntervalMs = 15000;
constexpr double kExpandFraction=0.85,kShrinkFraction=0.75;
inline uint32_t nextRadius(uint32_t r) {
  uint32_t decade=1;
  while(r/decade>=10)decade*=10;
  const uint32_t digit=r/decade;
  return digit<2?2*decade:digit<5?5*decade:10*decade;
}
inline uint32_t radiusFor(double distance,double fraction) {
  uint32_t radius=kMinRadius;
  // Great-circle distance cannot exceed 21,000 km.
  while(distance>fraction*radius&&radius<50000000)radius=nextRadius(radius);
  return radius;
}
class RangeController {
 public:
  uint32_t radius() const {return radius_;}
  void reset(){radius_=kMinRadius;initialized_=false;}
  ScaleChange update(uint64_t /*now*/,double distance,bool valid,bool fresh){
    if(!valid||!isfinite(distance)||distance<0){return ScaleChange::None;}
    if(!initialized_){initialized_=true;radius_=radiusFor(distance,kExpandFraction);return ScaleChange::Initial;}
    if(distance>kExpandFraction*radius_){
      const uint32_t required=radiusFor(distance,kExpandFraction);
      if(required>radius_){radius_=required;return ScaleChange::Expand;}
    }
    const uint32_t target=radiusFor(distance,kShrinkFraction);
    if(!fresh||target>=radius_){return ScaleChange::None;}
    radius_=target;return ScaleChange::Shrink;
  }
  ScaleChange update(uint64_t now,const Position& own,const ReceivedPosition& peer){
    const Relative r=relativePosition(own,peer.fix);
    return update(now,r.distanceM,peer.received&&r.valid,
      fixState(own)==FixState::Fresh&&peer.state(now)==FixState::Fresh);
  }
 private:
  uint32_t radius_=kMinRadius;
  bool initialized_=false;
};
// Circle clipping uses floating point coordinates before rounding. Segments
// crossing the viewport remain visible, even with both endpoints outside.
struct PlotPoint {double x=0,y=0;bool valid=false;};
inline PlotPoint plot(const Position& own,const Position& p,double scale,int rad){
  PlotPoint q;const Relative r=relativePosition(own,p);
  if(!r.valid||scale<=0)return q;
  const double a=r.bearingDeg*3.141592653589793/180;
  q.x=sin(a)*r.distanceM/scale*rad;q.y=-cos(a)*r.distanceM/scale*rad;
  q.valid=isfinite(q.x)&&isfinite(q.y);return q;
}
inline bool inside(const PlotPoint& p,int rad){return p.valid&&p.x*p.x+p.y*p.y<=double(rad)*rad;}
inline bool clip(PlotPoint a,PlotPoint b,int rad,Pixel& outA,Pixel& outB){
  if(!a.valid||!b.valid||rad<=0)return false;
  const double dx=b.x-a.x,dy=b.y-a.y;
  const double aa=dx*dx+dy*dy;
  double lo=0,hi=1;
  if(aa==0){if(!inside(a,rad))return false;}
  else {
    // Closest approach to the origin and the interval inside the circle.
    const double center=-(a.x*dx+a.y*dy)/aa;
    const double nx=a.x+center*dx,ny=a.y+center*dy;
    const double room=double(rad)*rad-nx*nx-ny*ny;
    if(room<0)return false;
    const double span=sqrt(room/aa);
    if(center-span>lo)lo=center-span;
    if(center+span<hi)hi=center+span;
    if(lo>hi)return false;
  }
  outA.x=int(lround(a.x+lo*dx));outA.y=int(lround(a.y+lo*dy));outA.valid=true;
  outB.x=int(lround(a.x+hi*dx));outB.y=int(lround(a.y+hi*dy));outB.valid=true;
  return true;
}
class AutoPosition {
 public:
  void reset(){enabled_=false;}
  void manual(uint64_t now){enabled_=true;next_=now+kShareIntervalMs;}
  bool due(uint64_t now,bool enabled,uint16_t id,bool available) {
    if(!enabled){reset();return false;}
    if(!enabled_){enabled_=true;next_=now+(id==101?1000:8500);}
    if(now<next_||!available)return false;
    next_=now+kShareIntervalMs;return true;
  }
 private:bool enabled_=false;uint64_t next_=0;
};
}
