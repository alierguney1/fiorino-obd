# Fiorino OBD

Fiat Fiorino 1.3 Multijet için Mac üzerinde çalışan yerel bir OBD-II kayıt uygulaması. Mac, ELM327 uyumlu adaptörden verileri okur ve sürücüye Türkçe yönergeler verir. Tek kişilik testte kilitli iPhone, Mac’in kablosuz mikrofonu olarak çalışır.

**Hedef araç** 2009 Fiorino Euro 4, 199A2000, Magneti Marelli MJD 6F3. **Öncelikli adaptör** JFIND JF327 BLE. Bu kombinasyon fiziksel araçta henüz doğrulanmadı. Uygulama sahte ölçüm üretmez. Kaydedilen bir düşüşün mekanik nedenini tek başına belirlemez.

## Mac’te başlatma

Python 3.11 veya daha yeni bir sürüm kurulu olmalı. Terminal’de proje klasörüne girin.

```bash
bash start.command
```

İlk çalıştırma internet üzerinden bağımlılıkları yerel bir sanal ortama kurar. Mac tarayıcısında Terminal’in verdiği `127.0.0.1` bağlantısı açılır. Portu değiştirmek için `--port 8766`, otomatik pencereyi kapatmak için `--no-open` ekleyebilirsiniz.

## Tek kişilik test

Aracı açık havada, hareketsiz, el freni çekili ve vites boştayken test edin. Motor soğukken, mekanik vuruntu veya yağ basıncı uyarısı varken devir testini yapmayın. İkaz, anormal ses veya bağlantı kaybında gazı bırakın. Sürüş sırasında kullanmayın.

1. **iPhone’u hazırlayın.** [Apple Süreklilik Kamerası](https://support.apple.com/tr-tr/102546) için uyumlu iPhone ve Mac’te aynı Apple Hesabı ve iki faktörlü doğrulama gerekir. Wi-Fi ile Bluetooth açık, Kişisel Erişim Noktası ve Mac’te internet paylaşımı kapalı olmalı. iPhone’da Ayarlar → Genel → AirPlay ve Süreklilik → Süreklilik Kamerası’nı açın.
2. **Telefonu sabitleyin.** Kilitli iPhone’u Mac’e yakın, aracın yanında sağlam bir standa yatay yerleştirin. Mikrofonu açıkta bırakın. Telefonu sıcak veya titreşen kaputa, motor bölmesine ya da hareketli parçaların yanına koymayın. Telefonda Safari, QR kodu veya Ses Kayıtları gerekmez.
3. **Mac’te bağlantıyı kurun.** Sürücü koltuğundan görebileceğiniz Mac’te **BLE → Tara → JFIND JF327 → Bağlan ve kaydet** adımlarını izleyin. Rölantide devir okunduğunu kontrol edin.
4. **Sesi doğrulayın.** Güdümlü test kartında **Motor sesini kaydet** seçeneğini açın. Mac’te tarayıcıya mikrofon izni verin. Giriş listesinde iPhone’u ve hareket eden seviye çubuğunu kontrol edin. Gerekirse Mac’te **Sistem Ayarları → Ses → Giriş** bölümünden iPhone’u seçip uygulamada **Yenile**’ye basın. Bu sırada yalnızca seviye ölçülür. Seçili mikrofon hazır değilse sesli kayıtla test başlamaz.
5. **Mac’ten başlatın.** **Güdümlü testi başlat** ile açılan onay penceresinde giriş adını kontrol edip **Başlat**’a basın. Mac ekranını açık, tarayıcıyı ön planda tutun. Büyük yazı o anki komutu, sayaç o adımın kalan saniyesini gösterir. “Sırada” satırı sonraki adımın önizlemesidir. İsterseniz testten önce **Mac’ten sesli yönerge** seçeneğini kapatabilirsiniz. Konuşma desteği tarayıcıya bağlıdır.
6. **Kaydı alın.** Test sonunda ses otomatik durur. **Panele dön** ile `audio_1.*` gibi bir dosyanın oturuma eklendiğini kontrol edin. **Kaydı bitir ve ayır** ve ardından ses dahil tüm dosyalar için **AI paketini indir** düğmesini kullanın. Tekrar sesli kayıt için **Yenile**’ye basın.

**Esc** veya **Testi durdur** ölçümü keser. Uygulama gaz pedalına müdahale etmez. Mikrofon ya da telemetri kesilirse gazı bırakın. Uygulama testi durdurmayı dener ve kısmi ses kaydı oluşabilir. Yükleme başarısız olursa oluşmuş kaydı sayfadan ayrılmadan **Ses kaydını Mac’e indir** bağlantısıyla saklayabilirsiniz.

## Adaptörler ve isteğe bağlı ağ erişimi

- **JF327** için diğer OBD uygulamalarını kapatın. Mac’te Terminal veya Python için Bluetooth erişimi gerekebilir. BLE bağlantısını Mac yönetir.
- **Klasik Bluetooth** için adaptörü macOS ile eşleştirin. Seri port sekmesinde cihazın `/dev/cu.*` bağlantısını seçin. Başlatma 38400 baud ile başarısız olursa 115200 denenir.
- **Wi-Fi adaptörü** için Mac'i adaptör ağına bağlayın. Hedef `192.168.0.10:35000`. Bazı adaptörler ağdaki cihazların birbirine erişimini engeller. Böyle bir ağda Mac panelini kullanın.

İkinci bir cihazdan telemetriye bakmak için isteğe bağlı olarak `bash start.command --lan` çalıştırıp aynı güvenilir Wi-Fi ağında QR kodunu okutun. Ağ paneli sesli veya görsel gaz komutu vermez. Güdümlü testi Mac’ten başlatın. Ağ panelinden de testi durdurabilirsiniz.

`--lan` tüm IPv4 arabirimlerinde HTTP açar. QR kodu, her başlatmada yenilenen erişim anahtarını taşır. Kodu ve Terminal ekranını paylaşmayın. Bağlantı şifrelenmez. Ortak ağlarda kullanmayın, internete port açmayın. Yanlış ağ arabirimi seçilirse ikinci cihaz için bağlantıdaki 127.0.0.1 yerine Mac’in yerel Wi-Fi IPv4 adresini yazın. Adresteki # işareti ve devamı korunmalı.

## İlk ölçüm

Aracı açık havada, hareketsiz, el freni çekili ve vites boştayken kullanın. Motor soğukken, mekanik vuruntu veya yağ basıncı uyarısı varken devir testini yapmayın. Anormal ses, ikaz veya bağlantı kaybında gazı bırakın ve durun. Uygulama gaz pedalına müdahale etmez. Sürüş sırasında paneli kullanmayın.

1. Önce rölantide kısa bir kayıt alın. Ham yanıtlar bölümünden `ATI`, `ATDP`, `ATDPN`, ECU adresi, PID listesi, GATT çifti ve gerçek yanıtları inceleyin. Basınç desteklenmiyorsa ekranda `null` kalır.
2. Üstteki hız, son beş saniyelik pencerede geçerli devir örneklerinden hesaplanır. Daha sık ölçüm için bağlanmadan önce **Devir ve rail önceliği** seçilebilir. Her gaz bırakmanın ilk iki saniyesinde rail kanalı varsa yalnız bu iki kanal okunur. Kalan sürede MAP ve MAF dörder turda bir okunur. Varsayılan mod her turda dört çekirdek kanalı okur.
3. **Güdümlü testi başlat** düğmesine basın. Ekranı açık ve sayfayı ön planda tutun. Ses için cihazın sesini kontrol edin. Konuşma desteği tarayıcıya bağlıdır. Oturumun saati Mac'te tutulur.
4. İsterseniz test bittikten sonra sabit rölantide **Derin taramayı başlat** seçeneğini kullanın. Bu sırada normal kayıt bekler. İptal edildiğinde mevcut sorgunun tamamlanması ve ELM ayarlarının geri yüklenmesi biraz sürebilir.
5. **Kaydı bitir ve ayır** ile oturumu kapatın. **Kaydı indir** düğmesi iki dosyayı tek ZIP içinde verir. Yanındaki menüden JSON ve CSV ayrı indirilebilir. En son Terminal’de Control+C ile çıkın.

| Süre | Etiket | Yönerge |
|---|---|---|
| 0–15 sn | `idle_baseline` | Gaz vermeden rölantiyi ölçün |
| 15–25 sn | `hold_1800_2000` | 1.800–2.000 d/dk aralığında tutun |
| 25–33 sn | `decel_dip_1` | Gazı tamamen bırakın |
| 33–38 sn | `snap_3000` | 2.800–3.000 d/dk aralığına çıkarın |
| 38–50 sn | `decel_dip_2` | Gazı tamamen bırakın |
| 50–60 sn | `idle_final` | Son rölantiyi kaydedin |

## Ölçümleri yorumlama

- **Hız** 15–25 Hz hedeftir. Sorgular seri çalışır. 25–35 ms/sorgu ile dört kanallı tur ek sorgular hariç 100–140 ms, yani yaklaşık 7–10 Hz eder. İki kanalda aynı varsayımla yaklaşık 14–20 Hz mümkündür. Hızlı yanıt eki `1` yalnız ilk okumada tek çerçeve doğrulanan CAN sensörlerinde kullanılır. Hata olursa ek kaldırılır. Yavaş kanallar 10 tura dağıtılır.
- **Zaman** `t_ms` bağlantı girişiminden itibaren Mac’in monoton saatinde yanıt tamamlanma anıdır. Aynı satırdaki sensörler farklı anlarda okunur. Her sorguda ayrı zaman, faz, gecikme ve ham yanıt vardır. Her testin başlangıcı `guided_tests[].start_ms` alanındadır. Fazlar yönergenin verildiği zaman aralıklarıdır. Gerçek pedal hareketi ölçülmez.
- **Grafik** Kesikli çizgi 805 d/dk hedefini gösterir. 780 d/dk altı kırmızı noktalarla işaretlenir. Rölanti odağı 680–940 d/dk aralığını büyütür. MAP/MAF ve EGR görünümlerinin ölçekleri bağımsızdır.
- **Basınç** `0123` gösterge basıncı için 0,1 bar/birim kullanır. Yedek `0122` manifold referanslıdır ve 0,00079 bar/birim kullanır. Türü `meta.rail_reference` belirtir. Aynı oturumda bu ikisi birleştirilmez. Doğrulanmamış üretici blokları bar veya enjektör düzeltmesi olarak yorumlanmaz.
- **Düşüş** Baz değer en az beş geçerli rölanti örneğinin medyanıdır. Her bırakma penceresinde minimum devir ve baz eksi minimum kaydedilir. Toparlanma süresi minimumdan sonra bazın ±10 d/dk bandına en az 500 ms kalacak şekilde ilk girişe kadardır. 300 ms üzerindeki örnek aralığı sürekliliği keser. Süre doğrulanamazsa `null` döner.
- **Rail karşılaştırması** Düşüşteki en düşük basınç, minimumu içeren baz altı aralığın başından toparlanmaya veya faz sonuna kadar aranır. Ayrıca minimum devre en yakın gerçek rail ölçümü, fark en fazla 150 ms ise işaretli zaman farkıyla verilir. Ara değer üretilmez.

## Okuma sınırları

Tüm taşıma türleri `fiorino/protocol.py` içindeki kesin komut listesini kullanır. Web arayüzü ve API serbest komut almaz. Arıza silme, güvenlik erişimi, yazma, aktüatör kontrolü ve rutin çalıştırma yoktur. Adaptör yapılandırma komutları ECU verisi yazmak için kullanılmaz.

- Standart başlatma `ATSP7 → ATSP6 → ATSP0` sırasıyla geçerli `0100` yanıtını arar. `0120`, `0140` ve devam biti olan sonraki PID haritaları okunur. Başlıklardan tek ECU seçilir. Standart `03` kayıtlı ve `07` bekleyen DTC yanıtları alınır. Kayıtlı bir DTC tek başına arızanın şu anda aktif olduğunu göstermez.
- BLE taramasında JFIND ve JF327 adları önceliklidir. Bilinen FFF0, FFE0, 18F0 ve Nordic UART profilleri gerçek bildirim ve yazma özellikleriyle denetlenir. Özel donanım yazılımlarında farklı GATT düzeni olabilir. Uygun çift yoksa uygulama durur.
- 29 bit tarama yalnız `18DA10F1` hedefinde ve `18DAF110` yanıt filtresiyle çalışır. ISO-TP akış kontrolü `30 00 00` kullanır. ELM ayarları onaylanmalı ve fiziksel adresten rölanti okunmalıdır. Hız bildiriliyorsa sıfır olmalıdır. Bu hedef her araçta geçerli olmayabilir.
- Normal derin tarama standart okuma, kimlik sorguları, 254 yerel blok ve 211 DID ile sınırlıdır. Pozitif bloklar ilk yanıtın üzerinden en az iki saniye geçince yeniden istenir. `changed_byte_offsets` alanı yanıt servisi ve kimliği çıkarıldıktan sonraki sıfır tabanlı veri konumlarını gösterir. Değişen baytlar tek başına mekanik teşhis sağlamaz.
- **Gelişmiş tarama** her seferinde ayrı seçilir. Yalnız o işlemde `0A`, `1902FF`, `1800FF00`, `1081`, `1003`, `1001` ve `3E00` kullanılabilir. Bu mod geçici teşhis oturumunu etkileyebilir. Uygun negatif yanıtlarda alternatif oturum denenir. Pozitif onay yoksa oturum açık varsayılmaz. Onaylı oturumda TesterPresent kullanılır. Oturum girişimi yapıldıysa çıkışta `1001` denenir. CAN filtresi ve akış kontrolü sıfırlanır, ELM yeniden başlatılır. Fiziksel kopmada geri yükleme garanti edilemez.

## Yapay zekâ ile değerlendirme ve ses kaydı

**AI paketini indir** düğmesi tek bir `fiorino_ai_paketi.zip` verir. Bu dosyayı Claude gibi bir yapay zekâya veya ses dosyası okuyabilen bir ajana yükleyin.

| Dosya | İçerik |
|---|---|
| `ai_report.md` | Oturum bilgisi, ölçüm geçerliliği notları, arıza kodları, faz bazında min/medyan/ortalama/maks/std tabloları, gaz bırakma düşüşleri, veri kalitesi, Marelli tarama özeti, ses zaman işaretleri ve hazır Türkçe talimat |
| `ai_summary.json` | Aynı özet, makine okunur biçimde. Pozitif Marelli bloklarının ham baytları da buradadır |
| `telemetry.csv` | Ham yanıt sütunu olmadan sade tablo. `t_s` saniyedir. Boş hücre ölçüm yok demektir |
| `fiorino_obd_session.json` | Tam kayıt |
| `audio_N.*` | Eklenen ses kayıtları |

- **Mac’ten otomatik kayıt** için iPhone veya başka bir mikrofon seçebilirsiniz. Kayıt test onayıyla başlar, test bitince durur ve oturuma eklenir. Başlangıç anı Mac’in oturum saatiyle saklanır. Kablosuz ses ve tarayıcı gecikmesi nedeniyle rapordaki faz zamanları yaklaşıktır. Test başlamazsa ses atılır. Mikrofonun adı ve cihaz kimliği rapora eklenmez.
- **Süreklilik kullanılamıyorsa** iPhone’da Ses Kayıtları ile testten önce kaydı başlatın. Yönergeleri Mac’te izleyin. Bitince dosyayı AirDrop ile Mac’e aktarın ve **Ses dosyası ekle** ile yükleyin.
- **Otomatik hizalama** Yüklenen dosya tarayıcıda çözülür. 100 ms’lik ses seviyesi eğrisi çıkarılır ve oturumun devir eğrisiyle her olası kaydırmada karşılaştırılır. Motor sesi devirle yükseldiği için en yüksek korelasyonu veren kaydırma başlangıç anıdır. Kaydın en az %60’ı oturumla örtüşmelidir. Korelasyon 0,35 altında kalırsa başlangıç boş bırakılır. Gaz verilen bir güdümlü test içeren kayıtlar en iyi sonucu verir. Sentetik denemelerde hata 0,1 sn civarındaydı. Gerçek kayıtta rüzgâr, konuşma ve fan sesi sonucu bozabilir. Raporda `r` değeri ve sesli yönergeler doğrulama için yer alır.
- Bir oturuma en fazla altı ses dosyası eklenir. Dosya başına sınır 60 MB’dir. Desteklenen biçimler m4a, mp3, wav, aac, webm, ogg, mp4 ve mov.
- Rapor teşhis koymaz. Soğuk motor, düşük örnekleme hızı ve okunamayan kanallar gibi ölçüm sınırlarını açıkça yazar. VIN’in seri numarası kısmı raporda gizlenir. Tam kayıt JSON dosyası VIN içerebilir.

## Kayıt dosyaları ve gizlilik

Mac’te `~/FiorinoOBD/sessions/<oturum>/` altında test, tarama ve bağlantı sonunda otomatik kayıt alınır. Ani güç kaybı son kayıttan sonraki bölümü kaybettirebilir. Yeni bağlantı panelde yeni oturum açar. Eski dosyalar diskte kalır.

- `fiorino_obd_session.json` içinde üst bilgiler, başlangıç komutları, PID haritası, DTC, telemetri, testler ve Marelli kayıtları bulunur. `transient_summary` en son tamamlanan testi gösterir. Öncekiler `guided_tests` ve `previous_snapshots` içinde tutulur.
- Eklenen ses kayıtları aynı klasöre `audio_N.*` adıyla yazılır.
- `fiorino_obd_session.csv` her tur için alanları, sensör zamanlarını ve JSON biçiminde `raw` sütununu içerir. O turda okunmayan alan `null` olur ve `raw` içinde anahtarı yoktur. Sorgulanıp geçerli yanıt alınamayan alanda değer `null` olur, gerçek `raw_response` saklanır. ELM istem sonlandırıcısı `>` dosyaya eklenmez.
- Kayıtlar araç kimlik numarası ve ECU kimlikleri içerebilir. Herkese açık repoya, issue veya ekran görüntüsüne ham kayıt eklemeyin. Uygulama kayıtları harici bir sunucuya göndermez.

## Geliştirme

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
node --test tests/*.test.js
```

Python testleri komut izinlerini, protokol çözümünü, zaman sınırlarını, bağlantısız API erişimini ve dışa aktarmayı kontrol eder. Node.js yalnızca arayüz testleri için gerekir. ECU simülatörü yoktur. Protokol testlerindeki sabit bayt dizileri yalnızca ayrıştırıcı kontrolleridir. iPhone mikrofonu ve adaptörle uçtan uca doğrulama için fiziksel cihazlar gerekir.

## Teknik kaynaklar

- [ELM Electronics ELM327 veri sayfası](https://www.elmelectronics.com/wp-content/uploads/2017/01/ELM327DS.pdf)
- [SAE J1979, PID 22 ve 23](https://law.resource.org/pub/us/cfr/ibr/005/sae.j1979.2002.pdf#page=67)
- [Bleak ve macOS izinleri](https://bleak.readthedocs.io/en/stable/backends/macos.html)
- [JFIND JF327 ürün bilgisi](https://www.jfindtech.com/jfind-jf327-bluetooth-obd2-scanner-diagnostic-tool/)
- [UDS teşhis oturumu servisleri](https://uds.readthedocs.io/en/latest/pages/knowledge_base/service.html)
- [CDC karbonmonoksit önlemleri](https://www.cdc.gov/carbon-monoxide/about/index.html)
