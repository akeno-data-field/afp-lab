#include "AFPMobileMessaging.h"
#include <string.h>

namespace afp { namespace mobilemsg {
namespace {
struct Kana { const char* roman; const char* kana; };
const Kana table[] = {
 {"a","あ"},{"i","い"},{"u","う"},{"e","え"},{"o","お"},
 {"ka","か"},{"ki","き"},{"ku","く"},{"ke","け"},{"ko","こ"},
 {"sa","さ"},{"shi","し"},{"si","し"},{"su","す"},{"se","せ"},{"so","そ"},
 {"ta","た"},{"chi","ち"},{"ti","ち"},{"tsu","つ"},{"tu","つ"},{"te","て"},{"to","と"},
 {"na","な"},{"ni","に"},{"nu","ぬ"},{"ne","ね"},{"no","の"},
 {"ha","は"},{"hi","ひ"},{"fu","ふ"},{"hu","ふ"},{"he","へ"},{"ho","ほ"},
 {"ma","ま"},{"mi","み"},{"mu","む"},{"me","め"},{"mo","も"},
 {"ya","や"},{"yu","ゆ"},{"yo","よ"},
 {"ra","ら"},{"ri","り"},{"ru","る"},{"re","れ"},{"ro","ろ"},
 {"wa","わ"},{"wo","を"},{"ga","が"},{"gi","ぎ"},{"gu","ぐ"},{"ge","げ"},{"go","ご"},
 {"za","ざ"},{"ji","じ"},{"zi","じ"},{"zu","ず"},{"ze","ぜ"},{"zo","ぞ"},
 {"da","だ"},{"di","ぢ"},{"du","づ"},{"de","で"},{"do","ど"},
 {"ba","ば"},{"bi","び"},{"bu","ぶ"},{"be","べ"},{"bo","ぼ"},
 {"pa","ぱ"},{"pi","ぴ"},{"pu","ぷ"},{"pe","ぺ"},{"po","ぽ"},
 {"kya","きゃ"},{"kyu","きゅ"},{"kyo","きょ"},
 {"sha","しゃ"},{"shu","しゅ"},{"sho","しょ"},{"sya","しゃ"},{"syu","しゅ"},{"syo","しょ"},
 {"cha","ちゃ"},{"chu","ちゅ"},{"cho","ちょ"},{"tya","ちゃ"},{"tyu","ちゅ"},{"tyo","ちょ"},
 {"nya","にゃ"},{"nyu","にゅ"},{"nyo","にょ"},
 {"hya","ひゃ"},{"hyu","ひゅ"},{"hyo","ひょ"},{"mya","みゃ"},{"myu","みゅ"},{"myo","みょ"},
 {"rya","りゃ"},{"ryu","りゅ"},{"ryo","りょ"},{"gya","ぎゃ"},{"gyu","ぎゅ"},{"gyo","ぎょ"},
 {"ja","じゃ"},{"ju","じゅ"},{"jo","じょ"},{"jya","じゃ"},{"jyu","じゅ"},{"jyo","じょ"},
 {"zya","じゃ"},{"zyu","じゅ"},{"zyo","じょ"},{"bya","びゃ"},{"byu","びゅ"},{"byo","びょ"},
 {"pya","ぴゃ"},{"pyu","ぴゅ"},{"pyo","ぴょ"},{"fa","ふぁ"},{"fi","ふぃ"},{"fe","ふぇ"},{"fo","ふぉ"},
 {"va","ゔぁ"},{"vi","ゔぃ"},{"vu","ゔ"},{"ve","ゔぇ"},{"vo","ゔぉ"},
 {"xa","ぁ"},{"xi","ぃ"},{"xu","ぅ"},{"xe","ぇ"},{"xo","ぉ"},{"xtu","っ"},{"xtsu","っ"},
 {"xya","ゃ"},{"xyu","ゅ"},{"xyo","ょ"}
};
bool vowel(char c) { return c=='a'||c=='i'||c=='u'||c=='e'||c=='o'; }
}
bool Composer::append(const char* s) {
  const size_t n=strlen(s);
  if (len_+n>kTextBytes) return false;
  memcpy(text_+len_,s,n+1); len_+=n; preset_=-1; return true;
}
bool Composer::insertLiteral(const char* s) {
  if(!s||!validText(s,strlen(s)))return false;
  Composer next=*this;
  if(!next.flush()||!next.append(s))return false;
  *this=next;return true;
}
bool Composer::replaceLast(const char* s) {
  if(!s||!validText(s,strlen(s))||!len_||pending_[0])return false;
  Composer next=*this;next.erase();
  if(!next.append(s))return false;
  *this=next;return true;
}
bool Composer::toggle() {
  if (!flush()) return false;
  japanese_=!japanese_; return true;
}
bool Composer::flush() {
  if (!pending_[0]) return true;
  if (strcmp(pending_,"n")!=0||(!doubleN_&&!append("ん"))) return false;
  pending_[0]=0; doubleN_=false; return true;
}
bool Composer::key(char c) {
  if (c<0x20||c>0x7E) return false;
  Composer next=*this;
  if (!next.process(c)) return false;
  *this=next; return true;
}
bool Composer::process(char c) {
  if (!japanese_) { char one[]={c,0}; return append(one); }
  if (c>='A'&&c<='Z') c=char(c-'A'+'a');
  if (c<'a'||c>'z') {
    if (c=='\''&&strcmp(pending_,"n")==0) return flush();
    if (!flush()) return false;
    switch(c) {
      case ',':return append("、");case '.':return append("。");
      case '?':return append("？");case '!':return append("！");case '-':return append("ー");
      default:{char one[]={c,0};return append(one);}
    }
  }
  if (strcmp(pending_,"n")==0) {
    if (c=='n') { if (!append("ん")) return false; doubleN_=true; return true; }
    if (!vowel(c)&&c!='y') { if (!flush()) return false; }
    else doubleN_=false;
  }
  const size_t old=strlen(pending_);
  if (old==1&&pending_[0]==c&&c!='n'&&!vowel(c)) {
    if (!append("っ")) return false;
    return true; // keep one consonant pending
  }
  if (old>=sizeof(pending_)-1) return false;
  pending_[old]=c; pending_[old+1]=0;
  const size_t n=old+1;
  bool prefix=strcmp(pending_,"n")==0;
  for (const auto& item:table) {
    if (strcmp(item.roman,pending_)==0) {
      if (!append(item.kana)) return false;
      pending_[0]=0; return true;
    }
    if (strncmp(item.roman,pending_,n)==0) prefix=true;
  }
  return prefix;
}
void Composer::erase() {
  const size_t n=strlen(pending_);
  if (n) { pending_[n-1]=0; doubleN_=false; return; }
  if (!len_) return;
  do { --len_; } while(len_&&(uint8_t(text_[len_])&0xC0)==0x80);
  text_[len_]=0; preset_=-1;
}
void Composer::clear() { len_=0; text_[0]=0; pending_[0]=0; doubleN_=false; preset_=-1; }
bool Composer::setPreset(size_t index) {
  const char* s=presetText(index);
  if (!s) return false;
  clear();
  if (!append(s)) return false;
  preset_=int(index); return true;
}
}}
