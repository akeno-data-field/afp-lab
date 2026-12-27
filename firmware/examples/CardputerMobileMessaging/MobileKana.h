#pragma once
#include <AFPMobileMessaging.h>
#include <string.h>
namespace mobile_kana {
using afp::mobilemsg::Composer;
inline const char* cell(unsigned row,unsigned col){
  static const char* const grid[5][10]={
    {"あ","か","さ","た","な","は","ま","や","ら","わ"},
    {"い","き","し","ち","に","ひ","み","","り",""},
    {"う","く","す","つ","ぬ","ふ","む","ゆ","る","を"},
    {"え","け","せ","て","ね","へ","め","","れ",""},
    {"お","こ","そ","と","の","ほ","も","よ","ろ","ん"}
  };
  static const char* const actions[]={"゛゜","ちい","ー","くう","もどる","おくる"};
  if(row<5&&col<10)return grid[row][col];
  return row==5&&col<6?actions[col]:"";
}
struct Pair {const char* from;const char* to;};
inline const char* transformed(const char* last,bool small){
  static const Pair voiced[]={
    {"か","が"},{"き","ぎ"},{"く","ぐ"},{"け","げ"},{"こ","ご"},{"が","か"},{"ぎ","き"},{"ぐ","く"},{"げ","け"},{"ご","こ"},
    {"さ","ざ"},{"し","じ"},{"す","ず"},{"せ","ぜ"},{"そ","ぞ"},{"ざ","さ"},{"じ","し"},{"ず","す"},{"ぜ","せ"},{"ぞ","そ"},
    {"た","だ"},{"ち","ぢ"},{"つ","づ"},{"て","で"},{"と","ど"},{"だ","た"},{"ぢ","ち"},{"づ","つ"},{"で","て"},{"ど","と"},
    {"は","ば"},{"ひ","び"},{"ふ","ぶ"},{"へ","べ"},{"ほ","ぼ"},{"ば","ぱ"},{"び","ぴ"},{"ぶ","ぷ"},{"べ","ぺ"},{"ぼ","ぽ"},{"ぱ","は"},{"ぴ","ひ"},{"ぷ","ふ"},{"ぺ","へ"},{"ぽ","ほ"},{"う","ゔ"},{"ゔ","う"}};
  static const Pair sizes[]={{"あ","ぁ"},{"い","ぃ"},{"う","ぅ"},{"え","ぇ"},{"お","ぉ"},{"つ","っ"},{"や","ゃ"},{"ゆ","ゅ"},{"よ","ょ"},
    {"ぁ","あ"},{"ぃ","い"},{"ぅ","う"},{"ぇ","え"},{"ぉ","お"},{"っ","つ"},{"ゃ","や"},{"ゅ","ゆ"},{"ょ","よ"}};
  const Pair* list=small?sizes:voiced;const size_t n=small?sizeof(sizes)/sizeof(Pair):sizeof(voiced)/sizeof(Pair);
  for(size_t i=0;i<n;++i)if(strcmp(last,list[i].from)==0)return list[i].to;
  return nullptr;
}
enum class Result:uint8_t { Ignored,Changed,Invalid,Back,Preview };
class Keyboard {
 public:
  unsigned row()const{return row_;}unsigned col()const{return col_;}
  void reset(){row_=col_=0;}
  Result key(char c,Composer& draft){
    switch(c){
      case ';':moveVertical(-1);return Result::Changed;
      case '.':moveVertical(1);return Result::Changed;
      case ',':moveHorizontal(-1);return Result::Changed;
      case '/':moveHorizontal(1);return Result::Changed;
      case ' ':return draft.insertLiteral(" ")?Result::Changed:Result::Invalid;
      default:if(c>='0'&&c<='9'){
        col_=c=='0'?9:unsigned(c-'1');if(row_==5||!*cell(row_,col_))row_=0;return Result::Changed;
      }
    }
    return Result::Ignored;
  }
  Result enter(Composer& draft){
    if(row_<5)return draft.insertLiteral(cell(row_,col_))?Result::Changed:Result::Invalid;
    if(col_==4)return Result::Back;
    if(col_==5)return draft.size()&&draft.flush()?Result::Preview:Result::Invalid;
    if(col_==2||col_==3)return draft.insertLiteral(col_==2?"ー":" ")?Result::Changed:Result::Invalid;
    const char* start=draft.text();const char* last=start+draft.size();
    if(last==start||*draft.pending())return Result::Invalid;
    do{--last;}while(last>start&&(uint8_t(*last)&0xc0)==0x80);
    const char* next=transformed(last,col_==1);
    return next&&draft.replaceLast(next)?Result::Changed:Result::Invalid;
  }
 private:
  unsigned row_=0,col_=0;
  void moveHorizontal(int d){
    const int width=row_==5?6:10;
    do{col_=unsigned((int(col_)+d+width)%width);}while(!*cell(row_,col_));
  }
  void moveVertical(int d){
    do{
      row_=unsigned((int(row_)+d+6)%6);
      if(row_==5&&col_>5)col_=5;
    }while(!*cell(row_,col_));
  }
};
}
