"""Conservative spelling fallback for Azerbaijani descriptive answers."""
import re

_WORDS = dict(zip(
    "ve men mene sirketin musterilerin sifarislerin satis ucun sirket sirketimiz isciler isci musteri musteriler sifaris sifarisler mehsul mehsullar idareetme lazimdir isteyirem isteyirik olsunlar gondermek odemis odenis melumat melumatlar qeydiyyat catdirilma numune sehife sehifeler istifadeci istifadeciler sayti duzeltmek hesabatlarin satislari satislar".split(),
    "və mən mənə şirkətin müştərilərin sifarişlərin satış üçün şirkət şirkətimiz işçilər işçi müştəri müştərilər sifariş sifarişlər məhsul məhsullar idarəetmə lazımdır istəyirəm istəyirik olsunlar göndərmək ödəmiş ödəniş məlumat məlumatlar qeydiyyat çatdırılma nümunə səhifə səhifələr istifadəçi istifadəçilər saytı düzəltmək hesabatların satışları satışlar".split(), strict=True))
_TOKEN = re.compile(r'https?://\S+|www\.\S+|[\w.+-]+@[\w.-]+|[\w-]+(?:[./_][\w-]+)+|\w+')

def correct(text):
    def word(match):
        raw = match[0]
        return _WORDS.get(raw, raw)
    return _TOKEN.sub(word, text)
