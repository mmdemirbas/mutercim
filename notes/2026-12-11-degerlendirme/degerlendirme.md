---
title: mütercim'in yaklaşımı hâlâ geçerli mi?
eyebrow: Değerlendirme
summary: Aralık 2026 itibarıyla mütercim'in durumu, Mayıs'tan beri alanda değişenler, kısıtların bugünkü hali ve sıradaki adımlar.
audience: Proje sahibi
date: 2026-12-11
lang: tr
---

> [!TLDR]
> Yaklaşım (sayfayı bölgelere ayırmak, metni okumak, çevirmek, yeniden dizmek) hâlâ alanın kullandığı yol. Ama mütercim bu yolu hiç uçtan uca yürümedi. Asıl darboğaz da çeviri değil, Arapçayı doğru okumak.
>
> - Kitabın tek bir sayfası bile çevrilmedi. Tek gerçek çalıştırma okuma aşamasında durdu ve okunan metin sayfada yok.
> - mütercim'de denenen dört okuma yolundan hiçbiri 200. sayfayı doğru vermedi. Mayıs'taki çeviri denemesi de uydurma bir metinle yapıldı. Aynı kitabı başka bir proje (11111-hadis) glif kimliklerinden okumuş: kayıtların %93'ünde harfler birebir doğru.
> - Sıradaki iş, doğrulanmış on sayfalık bir altın set kurmak. Sonra o set üstünde okuma yollarını yarıştırmak; 11111-hadis'teki glif okuyucusu da bu yollardan biri. En sonda ilk sayfayı uçtan uca çevirmek.

Belge soru sırasıyla ilerliyor ve baştan sona okunmak için yazıldı: her bölüm bir öncekinin cevabına dayanıyor. Ayrıntılı kanıt iki raporda: [proje durumu](#f/proje-durumu.md) kodu ve denemeleri, [alan taraması](#f/alan-taramasi.md) Mayıs'tan bu yana dışarıda neyin değiştiğini anlatıyor. Örnek sayfa baştan sona aynı: *Anfas* kitabının 200. PDF sayfası (basılı sayfa 205).

## Bugün mütercim ne yapıyor? {#bugun}

Yedi aşamalı bir hat var: her aşama bir öncekinin çıktısını alıyor ve iş sayfa sayfa ilerliyor. Kod, Mart'taki yedi aşamalı tasarımın üstüne Mayıs'ta eklenenlerden oluşuyor. Mayıs'taki yön notunun istediği tek "parse" aşaması, parçalı çeviri ve Docker'ın azaltılması hiç yazılmadı. 20 Mayıs'tan beri yalnız yedi bakım commit'i var (29 Kasım).

```mermaid
flowchart LR
  cut["cut<br/>PDF → 300 DPI görüntü<br/>✓ çalıştı"]:::ok --> layout["layout<br/>DocLayout-YOLO kutuları<br/>✓ çalıştı"]:::ok
  layout --> ocr["ocr<br/>Qari 2B, CPU<br/>✗ 120 sn'de zaman aşımı"]:::fail
  ocr --> read["read<br/>görsel LLM metni okur<br/>✗ uydurdu, JSON yarıda kaldı"]:::fail
  read --> solve["solve<br/>okuma sırası, sözlük<br/>— hiç çalışmadı"]:::never
  solve --> translate["translate<br/>sayfa başına bir LLM çağrısı<br/>— hiç çalışmadı"]:::never
  translate --> write["write<br/>md · LaTeX · Typst · docx<br/>— hiç çalışmadı"]:::never
  classDef ok fill:var(--series-3-soft),stroke:var(--series-3),color:var(--text)
  classDef fail fill:var(--series-4-soft),stroke:var(--series-4),color:var(--text)
  classDef never fill:var(--series-8-soft),stroke:var(--series-8),color:var(--text)
```

*Kaynak: 22 Mart 2026 çalıştırmasının günlüğü ve çıktıları (`example/output/`). Kitap üstünde başka çalıştırma yok.*

Kod sağlam: derleme ve `go vet` temiz, 586 testin 586'sı geçiyor (alt testlerle 940). Eksik olan kodun kalitesi değil, gerçek bir kitapla sınanmamış olması. README'deki hızlı başlangıç da yazıldığı gibi çalışmıyor. Varsayılan modeller bulutta, bulut ise açık izin verilmeden kapalı. Örnek yapılandırma da Arapçadan Arapçaya çeviriyor.

## "Düzen korunuyor" ne demek, bugün korunuyor mu? {#duzen}

Bugün korunmuyor. Dört çıktı biçiminin dördü de metni bölge türüne göre yeniden akıtıyor ve kutuların sayfadaki konumunu kullanmıyor. Sonuç yapıyı koruyor (başlık, dipnot, sayfa sonu), sayfanın görünüşünü korumuyor. Mayıs'ta istenen ikinci mod, yani metni asıl sayfadaki yerine koyan "strict-PDF", hiç yazılmadı.

Bu iki mod iki ayrı iş görüyor; biri ötekinin eksik hali değil:

```oku-compare-grid
{"cards":[{"t":"Yeniden dizmek (reflow)","b":"Metin yeni bir sayfaya baştan dizilir. Yapı ve sayfa eşleşmesi korunur; satırların yeri, sütun genişlikleri, süslemeler korunmaz. Türkçe metin Arapçadan uzun ya da kısa olabilir; taşma sorunu yoktur. Uygun olduğu yer: kitaplar. mütercim'in bugün yaptığı bu."},{"t":"Yerinde yerleştirmek (overlay)","b":"Asıl sayfadaki yazı silinir, çeviri aynı kutulara basılır. Görünüş birebir korunur; metin kutuya sığmazsa punto küçülür ya da taşar. Uygun olduğu yer: görseller, afişler, formlar, tek sayfalık belgeler. Recep görseli bu yolla yapıldı. mütercim'de yok."}]}
```

**Karar (11 Aralık):** kitapta da hedef, sayfa tutan ve düzeni korunmuş bir çıktı. Bunun imkânsız ya da anlamsız olduğu yerde çıktı esneyebilir, ne kadar esneyeceğini kullanıcı seçer. Yani iki kart iki ayrı hedef değil, tek bir modun iki ucu: en sıkı ucu yerinde yerleştirme, en gevşek ucu bugünkü yeniden dizgi. Arada basamaklar var:

```mermaid
flowchart LR
  a["Kutuya sığdır"] --> b["Puntoyu bir tabana<br/>kadar küçült"] --> c["Bölgenin yanındaki<br/>boşluğu kullan"] --> d["Sayfa içinde<br/>yeniden akıt"] --> e["Ek sayfaya taşı<br/>sayfa eşleşmesi bozulur"]
  classDef sik fill:var(--series-3-soft),stroke:var(--series-3),color:var(--text)
  classDef gevsek fill:var(--series-8-soft),stroke:var(--series-8),color:var(--text)
  class a,b sik
  class d,e gevsek
```

*Önerilen esneme sırası; soldan sağa gidildikçe düzenden daha çok taviz verilir. Sıra ve taban bir denemeyle kesinleşecek.*

Bu kararın açtığı üç tasarım sorusu var:
- **Sütun sırası:** Sağdan sola sayfa soldan sağa dönerken sütunların yeri aynalansın mı? Recep görselinde numaraları soldan sağa çevirmiştik; kitapta bu bir seçenek olmalı.
- **Sayfa zemini:** Dijital PDF'te metin nesneleri kaldırılır, süsleme ve grafik olduğu gibi kalır. Taranmış PDF'te bölge içindeki yazı silinir, ya da süslemeler taramadan kesilip temiz bir sayfaya konur.
- **Dizgi motoru:** PyMuPDF, Typst (ölçüp yerleştirme) ya da HTML ve Chromium. Recep görseli Chromium'la ve bütün kutulara ortak punto arayan bir sığdırma işleviyle yapıldı.

## Asıl darboğaz neden okuma? {#okuma}

Çünkü bugüne kadar dört ayrı okuma yolu denendi ve hiçbiri 200. sayfanın Arapçasını doğru vermedi. Tablo, sayfada gerçekte yazanı her yolun verdiğiyle yan yana koyuyor:

| | Sayfada yazan | Görsel LLM (Mart) | MinerU VLM (Mayıs) | PDF metin katmanı |
|---|---|---|---|---|
| Sayfa başlığı | حرف الألف مع الصاد | حرز الأَلف مع الصاد | bakılmadı | حرف األلف مع الصاد |
| Söz numaraları | ١٥٣٠ – ١٥٣٧ | ١٤٦٨ – ١٤٧١ | 1045, 1040, 1047 | Batı rakamıyla; ١٥٣٠ için 1531 |
| İlk söz | أَصَبْتَ بَعْضاً وَأَخْطَأْتَ بَعْضاً | أَصبَحتُ بِصُحْبَةٍ أَبَداً… | أَصْبَتَ بَعْضًا وَأَنْحُطَأَتَ بَعْضًا | harfler yerinde, harekeler dağılmış |
| Şerhin ilk satırı | رأى رجل رؤيا ، فجاء للنبي ﷺ يرويها له | — | رأى رجل رؤيا، ف Jeans للني يربها له | bakılmadı |
| ﷺ işareti | ﷺ | — | 炎症 | bakılmadı |

*Görsel LLM: [`example/output/read/Anfas1/200.json`](#f/example/output/read/Anfas1/200.json). MinerU: [`notes/spike/mineru/out/Anfas1/vlm/Anfas1.md`](#f/notes/spike/mineru/out/Anfas1/vlm/Anfas1.md). Metin katmanı: `pdftotext -f 200 -l 200`. Sayfa görüntüsüyle bu oturumda karşılaştırıldı.*

Dördüncü yol Qari'ydi ve hiç metin üretmedi. CPU'da 43 bölgelik istek 120 saniyede zaman aşımına uğradı. Belgelerdeki "Qari WER 0,16 / CER 0,06" model kartının sayısı; bu kitapta ölçülmedi.

Bunun Mayıs kararlarına üç etkisi var:

- **Gemma'nın kalite hükmü gerçek metinle verilmedi.** Çeviri denemesi görsel LLM'in uydurduğu metinle yapıldı. "Tek zayıflık" diye not edilen çeviri (حرز → "koruma"), yanlış okunmuş kelimenin doğru çevirisiydi. Gemma'nın Türkçesinin akıcı olduğu bulgusu duruyor. "Yayın kalitesi" hükmünü ise gerçek metinle yeniden vermek gerekiyor.
- **MinerU'nun reddi yerinde, gerekçesi kısmen yanlış.** VLM modu düzeni iyi buldu ama metni kirletti: yanlış numaralar, Latin ve Çin harfleri. Ancak Mayıs notunun "yanlış okudu" diye işaretlediği fiil (أَصْبَتَ) sayfada aynen öyle yazıyor. Yanlış olan, kıyas için alınan referanstı.
- **Typst denemesi geçerli.** Dizgi testi için metnin doğru olması gerekmiyor; Arapça şekillendirme ve harekeler düzgün çıktı.

Tablonun son sütunu mütercim'in hiç kullanmadığı bir yolu gösteriyor. Kitap dijital doğumlu: Word'den PDF'e basılmış, Arapça yazı tipleri gömülü. Metin katmanındaki hatalar rastgele değil, kalıp halinde: lâm-elif sırası kayıyor (الألف → األلف), ف harfi غ'ye dönüşüyor (الأنفاس → الأنغاس), harekelerin sırası bozuluyor. MinerU'nun "pipeline" modunun numaraları doğru vermesi de büyük ihtimalle bundan: bozulma kalıbı metin katmanıyla harfi harfine aynı, yani OCR yapmamış, katmanı okumuş olmalı. Bu bir çıkarım; MinerU hangi yolu seçtiğini kaydetmemiş.

```oku-insight
{"b":"Bu yol başka bir projede bu kitap için zaten yürütüldü: 11111-hadis, Anfas'ı glif kimliklerinden okuyarak 9.691 kaydın 9.020'sinde harfleri birebir doğru çıkardı."}
```

Kalıp halindeki hatanın sebebi şu: metin katmanındaki kod noktaları birçok bitişik harf için yanlış, ama glif kimlikleri her gömülü yazı tipi alt kümesinde aynı ve aynı şekli çiziyor. 11111-hadis'teki betik (`hadis-book/scripts/print_text.py`, 29 Kasım 2026; depo özel) her glif kimliğini bir kez metne eşleyen bir tabloyla sayfanın tam metnini harekeleriyle geri kuruyor. Ölçüm: 9.691 kaydın 9.642'si basılı bir girdiyle eşleşti, 9.020'sinde harfler birebir aynı. Bu yol mütercim'e taşınırsa, dijital doğumlu kitaplarda OCR'a hiç gerek kalmayabilir. Harfleri birebir tutmayan 671 kaydın (49'u hiçbir girdiyle eşleşmedi) nedeni bu değerlendirmede incelenmedi.

## Mayıs'tan beri alanda ne değişti? {#alan}

Mayıs araştırması belge ayrıştırmayı, yerel çeviriyi ve dizgiyi taramıştı. Hazır çeviri araçlarını, ticari belge çevirisi API'lerini, boşluk doldurmayı (inpainting) ve görsel düzenleme modellerini taramamıştı. Tabloda Mayıs'taki her seçimin bugünkü durumu var. Durum sütunu dört değer alıyor: *duruyor*, *zayıfladı*, *aşıldı*, *yeni*.

| Mayıs'taki seçim | Bugün | Kanıt | Denenecek |
|---|---|---|---|
| Okuma için ayrı ayrı adımlar: DocLayout-YOLO, ardından Qari, ardından görsel LLM | **zayıfladı** | Tek modelli ayrıştırıcılar artık düzeni, okuma sırasını ve metni tek geçişte veriyor. PaddleOCR-VL-1.8 (3 Aralık 2026, 0,9B): üreticinin MDPBench ölçümünde Arapça puanı 76,26'dan 94,20'ye çıkmış; okuma sırasını tahmin eden yeni bir düzen modeli var. Harekeli klasik Arapçada ölçülmemiş, kartında Apple silicon yolu yok. | Altın sette, Qari ve metin katmanıyla yan yana |
| Tek "parse" aşaması için MinerU 2.5-Pro | **aşıldı** | Bizim çıktımız kirli (yukarıda). Üçüncü taraf MORE ölçümünde (Temmuz 2026) MinerU genelde son sırada (48,85), Arap alfabesinde PaddleOCR-VL önde (80,45). Ölçümün yazarları rakip bir modelin üreticisi Tencent'te çalışıyor. | Yeniden denemeye gerek yok |
| İki sütunlu sağdan sola sayfa için geometriye dayalı sıra düzeltmesi | **duruyor** | Bir ayrıştırıcının okuma sırasını bizim sayfalarımızda doğru verdiği gösterilene kadar gerekli. | PaddleOCR-VL-1.8'in sırasını elle kontrol edilmiş iki sütunlu sayfalarda ölç |
| Çeviri: Gemma 3 27B, 4 bit, MLX | **aşıldı** | Gemma 4 (2 Nisan 2026) Apache 2.0 lisanslı; 31B yoğun ve 26B uzman karışımı (etkin 3,8B) sürümleri var. Lisans sorusu böylece kapanıyor. Arapçadan Türkçeye, hele dini ya da klasik metinde, hiçbir model için ölçüm yok; WMT26'da bu dil çifti yok. | Gemma 3 ile Gemma 4'ü doğru metin üstünde karşılaştır, saniyedeki token sayısını da ölç |
| Dizgi: XeLaTeX referans, yanında Typst | **duruyor** | Typst 0.15 değişken yazı tiplerini ve ebced numaralandırmayı ekledi. Taban çizgisiyle ilgili bir değişiklik eski belgeleri bozuyor. Değişiklik listesinde sağdan sola yazıyla ilgili bir madde yok. | Sürüme geçerken Typst denemesini yeniden çalıştır |
| Hazır çeviri araçları (taranmadı) | **yeni** | BabelDOC bakımlı (0.8.2) ama kendi belgesi "çoğunlukla İngilizceden Çinceye; diğerleri sınanmadı" diyor. Metin katmanı istiyor, Arapça dil listesinde yok. | Kitaplar için benimseme |
| Ticari API'ler (taranmadı) | **yeni** | Google taranmış PDF'i ve sağdan sola yazıyı işliyor, ama taranmış girdide istek başına 20 sayfa sınırı var. Azure görüntü çevirisi ve isteğe bağlı GPT-5.x modu ekledi. DeepL görüntü kabul ediyor, her PDF'i en az 50.000 karakter sayıyor. | Kıyas için bir kez, dijital bir PDF ile |
| Görsel düzenleme modelleri (taranmadı) | **yeni** | MultiTextEdit (Mayıs 2026): sınanan 12 modelin hepsinde en çok bozulan yazılar Arapça ve İbranice. En iyisi Nano Banana 2, açık ağırlıklılar arasında en iyisi Qwen-Image-Edit-2511. | Yalnız tek görsellerde, bugünkü silip yeniden dizme yöntemiyle yan yana |
| Taranmış sayfada yazıyı silmek (taranmadı) | **yeni** | LaMa'nın bakımlı bir halefi bulunamadı; incelenen araçlar beyaz kutuya düşüyor. | Gerekirse; kitaplarda yeniden dizildiği için gerekmiyor |

*Bu oturumda kendim doğruladığım tek satır PaddleOCR-VL-1.8 sayıları: model kartını okudum, 76,26 → 94,20 orada yazıyor. Diğer satırlar alan taraması raporundan, her birinin kaynak bağlantısı orada. Benchmark sayıları aksi yazmıyorsa üreticinin kendi ölçümü; hiçbiri bizim kitaplarımızda ölçülmedi.*

## Kısıtlardan hangileri hâlâ geçerli? {#kisitlar}

Kısıtların çoğu duruyor. Değişen üç şey var: biri yanlış bir varsayım, biri Mac'te ters çalışan bir karar, biri de işin telefondan yönetilmesi gereği.

| Kısıt | Nerede yazılı | Bugün | Not |
|---|---|---|---|
| Öncelik sırası: kalite, sadelik, sonra hız, sonra bakım | yön notu, 12 Mayıs | geçerli | |
| Yerel öncelikli; bulut yalnız açık izinle | plan, 12 Mayıs; kodda zorunlu | geçerli | Varsayılan yapılandırma bununla çelişiyor; düzeltilmeli. Karar (11 Aralık): altın sette tavan ölçümü için bulut modelleri kullanılabilir (ajans'taki Antigravity ve Claude oturumları). Hattın kendisi için kısıt aynen duruyor. |
| Dilden bağımsız çekirdek, Arapça bir eklenti | 12 Mayıs | geçerli | İki yerde Arapça hâlâ koda gömülü. |
| İki düzen modu: strict-PDF ve reflow | 12 Mayıs | **11 Aralık'ta değişti** | Tek mod: sayfa tutar ve düzen korunur, gerektiğinde basamak basamak esner; reflow en gevşek basamak. Bugün yalnız reflow var. |
| Yenisi daha iyi olduğu kanıtlanmadan eski yol silinmez | sahibin geri bildirimi, 12 Mayıs | geçerli | Kanıt için altın set gerekiyor ve bugün yok. |
| Model lisansı önemsiz (kişisel kullanım) | 12 Mayıs | geçerli | Gemma 4 Apache olduğu için soru zaten kapandı. |
| İş yükü Arapça İslami kitaplar; iki sütun "nadir" | 12 Mayıs | kısmen yanlış | Örnek sayfa 200'ün üst bloğu iki sütunlu. |
| Donanım: M1 Max, 64 GB | deneme makinesi | geçerli | 11 Aralık'ta teyit edildi. |
| Tek çalışma bağımlılığı Docker | Mart | zayıfladı | uv ve Typst zaten Docker dışında çalışıyor. MLX Metal'i kullandığı için Docker içinde çalışamıyor. Qari Docker'da CPU'yla zaman aşımına uğradı. Mac'te doğrudan çalışmak, Docker'ı Linux ve CI'ya bırakmak daha uygun. |
| Toplu iş yavaş olabilir: yerelde 100 sayfa yaklaşık 8 saat | 12 Mayıs | geçerli | Uzun işler zaten gözetimsiz çalışıyor. |
| Her PDF taranmış sayılır | yazılı değil, kodda | **yanlış varsayım** | Anfas dijital doğumlu. Karar (11 Aralık): ikisi de desteklenir; dijital PDF'in ek bilgisi (metin katmanı, yazı tipi, vektör grafik) kullanılır, taranmış PDF onsuz çalışır. |
| Paralellik yok | yazılı değil; `--concurrency` belgelenmiş ama bir şey yapmıyor | düzeltilmeli | Ya uygulanmalı ya belgeden çıkarılmalı. |
| Çıktı token sınırı yalnız Claude için ayarlı | yazılı değil, kodda | düzeltilmeli | Mart'taki okuma yanıtı yarıda kesildi; sınır ayarlanmalı, büyük sayfalar bölünmeli. |
| İş telefondan yönetilir | **yeni** | eklenmeli | Bir kitabın çevirisi ajans panosunda bir operasyon olmalı. Sonuç telefonda sayfa sayfa, asıl ile çeviri yan yana incelenebilmeli. |

## Ne ekleyelim, hangi sırayla? {#sira}

Öneri. Gerekçesi yukarıdaki bulgular; sıranın mantığı, her adımın bir öncekinin ölçüm aracını kullanması.

```oku-step-flow
{"steps":[{"t":"1. Altın set","b":"On sayfa: Anfas'tan altı (düz şerh, iki sütunlu blok, dipnot, başlık sayfası), başka bir kitaptan dört (biri taranmış). Her sayfanın Arapçası elle doğrulanmış metin olarak saklanır. Ölçütler: harekeli karakter hata oranı, okuma sırası, tarziye işaretleri. Kitabın dijital bir baskısı (ör. Şamile'de) varsa referans oradan alınabilir; bu henüz bir aday, doğrulanmadı."},{"t":"2. Okuma yarışı","b":"Aynı on sayfada dört yol: 11111-hadis'teki glif kimliği okuyucusu (dijital PDF'ler için), PaddleOCR-VL-1.8, Qari ve tavan ölçümü olarak bir öncü görsel model (ajans'taki Antigravity ya da Claude oturumuyla, yalnız bu sette). Kazanan girdi türüne göre seçilir: dijital PDF metin katmanıyla, taranmış PDF en iyi OCR'la okunur."},{"t":"3. Çeviri karşılaştırması","b":"Doğru Arapça metin üstünde Gemma 3 27B ile Gemma 4 31B ve 26B-A4B; hız da ölçülür. Mevcut glossary.yaml terim tutarlılığını sınar. Sonuçlar, sizin telefondan yan yana okuyabileceğiniz bir sayfada toplanır."},{"t":"4. Yerleştirme denemesi","b":"Altın setin sayfalarında, çevrilmiş metni asıl kutularına esneme basamaklarıyla yerleştirmek: dijital PDF'te metin nesnelerini kaldırıp grafiği koruyarak, taranmış PDF'te bölge içindeki yazıyı silerek. Dizgi motorunu (PyMuPDF, Typst, Chromium) bu deneme seçer. Recep görseli bunun tek sayfalık örneği; görsel düzenleme modelleri de burada kıyaslanır."},{"t":"5. İlk uçtan uca bölüm","b":"Önce bir sayfa, sonra bir bölüm, sonra kitap: okuma, çeviri, sayfa tutar yerleştirme. Panoda bir operasyon olarak çalışır; sonuç telefonda asıl ile yan yana incelenir."}]}
```

Birinci adım hepsinin önünde, çünkü Mayıs'taki karışıklık doğrulanmış bir referans olmamasından çıktı. Altın set olmadan hiçbir okuma ya da çeviri modeli için "daha iyi" denemez; "kanıtlanmadan silinmez" kısıtı da işletilemez.

Yanında yapılacak küçük işler:
- README'deki hızlı başlangıç ve örnek yapılandırma, Arapçadan Arapçaya çeviri hatası dahil.
- `--concurrency` bayrağı.
- Okuma aşamasında çıktı token sınırı ve sayfayı bölme.
- Model değiştiğinde (failover) yanlış model adının kaydedilmesi.
- Ayrıştırıcı sürümlerini sabitlemek: MinerU Mayıs'tan beri 53 sürüm çıkardı, Docling 76.

Sadeleştirme fırsatı da var: okuma yarışında tek bir ayrıştırıcı kazanırsa cut, layout, ocr ve read aşamaları tek bir aşamada birleşir. Mayıs'taki yön notunun hedefi de buydu. "Kanıtlanmadan silinmez" kuralı gereği eski yol, yenisi altın sette daha iyi çıkana kadar kalır.

## Hangi kararlar verildi? {#kararlar}

Proje sahibi 11 Aralık'ta dört soruyu cevapladı; kararlar [`docs/DECISIONS.md`](#f/docs/DECISIONS.md) dosyasına da işlendi.

| Soru | Karar |
|---|---|
| Taranmış kitaplar da var mı? | Var. İkisi de desteklenir; dijital PDF'in ek bilgisi varsa kullanılır. |
| Kitapta "düzen korunsun" ne demek? | Olabildiğince sayfa tutsun ve düzen korunsun. İmkânsız ya da anlamsız olduğu yerde esneme seçeneği olsun. |
| Altın sette bulut modeli kullanılabilir mi? | Evet. ajans'taki Antigravity ve Claude oturumlarından uygun olanlar. |
| Makine hâlâ M1 Max, 64 GB mı? | Evet. |

## Kaynaklar {#kaynaklar}

- [Proje durumu raporu](#f/proje-durumu.md): kod, denemeler, kısıtlar, testler (11 Aralık 2026).
- [Alan taraması raporu](#f/alan-taramasi.md): Mayıs'tan bu yana değişenler, her iddianın kaynağıyla (11 Aralık 2026).
- [PaddleOCR-VL-1.8 model kartı](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8): bu oturumda okundu.
- [MORE benchmark](https://arxiv.org/html/2607.02956), [MultiTextEdit](https://arxiv.org/html/2605.08163), [Gemma 4 model kartı](https://gemma.ai/models/gemma-4/model-card/), [BabelDOC](https://github.com/funstory-ai/BabelDOC), [Google belge çevirisi](https://docs.cloud.google.com/translate/docs/advanced/translate-documents), [Typst 0.15 değişiklikleri](https://typst.app/docs/changelog/0.15.0/), [WMT26](https://aclanthology.org/2026.wmt-main.48/): alan taraması raporundan.
