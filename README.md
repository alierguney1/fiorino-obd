# OBD Logger

Mac'te çalışan yerel OBD-II kayıt uygulaması (ELM327, Türkçe yönergeler; tek kişilik testte kilitli iPhone kablosuz mikrofon olarak kullanılır).

- **Araç:** Standart OBD-II (Mod 01) verileri okunur. Marelli MJD 6F3 taraması isteğe bağlıdır ve yalnız o ECU'da anlamlıdır. Test fazları ve rölanti çizgileri (805 / 780 d/dk) dizel bir motora göre ayarlıdır.
- **Öncelikli adaptör:** JFIND JF327 BLE (fiziksel araçta henüz doğrulanmadı).
- **Sınır:** Sahte ölçüm üretmez; mekanik nedeni tek başına belirlemez; gaz pedalına müdahale etmez.

## Güvenlik ve Mac'te başlatma

- **Güvenlik:** Açık havada, hareketsiz, el freni çekili, vites boşta test edin. Motor soğukken, vuruntu veya yağ basıncı uyarısı varken devir testi yapmayın. İkaz, anormal ses, mikrofon veya telemetri kaybında gazı bırakın. Sürüş sırasında kullanmayın.
- **Başlatma:** Python 3.11+ gerekir; ilk çalıştırma bağımlılıkları yerel `.venv`'e kurar ve Terminal'in verdiği `127.0.0.1` adresini açar.
  ```bash
  bash start.command               # --port 8766 (port), --no-open (otomatik pencere kapalı)
  bash start.command --vehicle "2015 model, 1.5 dizel"   # isteğe bağlı; AI raporuna yazılır
  ```

## Tek kişilik test

### Dört adım
1. **Ses kaydı:** Telefonu kilitleyip Mac yakınında yatay/sabit tutun. **iPhone → iPhone’u bul** → izin → **3 saniye kaydet** → dinleyin (araç bağlantısı gerekmez; örnek adımdan çıkınca silinir) → **Araç bağlantısına geç**.
2. **Araç bağlantısı:** Diğer OBD uygulamalarını kapatın. **Bluetooth LE → Cihaz ara → JFIND JF327 → Bağlan ve kaydet**. Rölanti devrini görünce **Test hazırlığına geç**.
3. **Test:** Telefonu araç yanında güvenli standa, mikrofonu açık koyun (sıcak/titreşen kaput, motor bölmesi ve hareketli parçalardan uzak). Mac'i açık ve ön planda tutun. **Güdümlü testi başlat** → giriş adını kontrol → **Başlat** (isteğe bağlı: **Mac komutları sesli de okusun** kapatılabilir). **Esc** veya **Testi durdur** ölçümü keser.
4. **Sonuçlar:** Ses otomatik durur → **Panele dön** → sesin eklendiğini doğrulayın → **Kaydı bitir ve ayır** → **Test paketini indir** (yeni bağlantıdan önce indirin).

Grafikler: **Canlı veriler ve grafikler**. Marelli taraması/ham yanıtlar: **Gelişmiş araçlar**. Yükleme başarısız olursa sayfadan çıkmadan **Ses kaydını Mac’e indir**.

### iPhone bağlanmıyorsa
- **Sistem Ayarları → Ses → Giriş:** iPhone görünüyorsa seçip seviyeyi test edin; uygulamada **iPhone görünmüyor veya ses gelmiyor → Mac’te seçili girişi dene**. iPhone modunda doğrulanmamış girişle kayıt başlamaz; özel ad için **Mac / diğer** kullanın.
- **Listede yoksa:** Aynı Apple Hesabı, 2FA, Wi-Fi/BT açık; Kişisel Erişim Noktası, internet paylaşımı, AirPlay, Sidecar kapalı; iPhone'da Ayarlar → Genel → AirPlay ve Devamlılık → Süreklilik Kamerası açık. Gerekirse USB ile bağlayıp Güven → kilitleyin. [Apple gereksinimleri](https://support.apple.com/tr-tr/102546).
- **Geç görünme / izin:** İlk aramada bulunamazsa 30 sn yoklanır (izin reddedilirse tekrar denemez; **Tekrar ara**). Çalışan girişten otomatik geçilmez. Reddedildiyse [Mac mikrofon izinleri](https://support.apple.com/tr-tr/guide/mac-help/mchla1b1e1fe/mac) ve Safari → Ayarlar → Web Siteleri → Mikrofon (`127.0.0.1`).
- **Alternatifler:** **Sonradan ekle** (iPhone Ses Kayıtları) veya **Ses kaydı olmadan devam et**.

## Adaptörler ve LAN erişimi

- **JF327 (BLE):** Diğer OBD uygulamalarını kapatın; Mac'te Terminal/Python Bluetooth izni gerekebilir.
- **Klasik BT:** macOS ile eşleştirip `/dev/cu.*` seçin (`38400` başarısızsa `115200` baud).
- **Wi-Fi adaptörü:** Adaptör ağına bağlanın, hedef `192.168.0.10:35000` (AP izolasyonunda Mac panelini kullanın).
- **İkinci cihaz (`--lan`):** `bash start.command --lan` tüm IPv4 arabirimlerinde **şifresiz HTTP** açar; QR/Terminal paylaşmayın (anahtar her başlatmada yenilenir), ortak ağda kullanmayın, port açmayın. Yanlış arabirim seçilirse `127.0.0.1` yerine Mac IPv4 yazın (`#` ve devamını koruyun). LAN paneli gaz komutu vermez, testi durdurabilir.

## İlk ölçüm ve test fazları

1. Rölantide kısa kayıt alın; `ATI`, `ATDP`, `ATDPN`, ECU adresi, PID listesi, GATT çiftini kontrol edin (desteklenmeyen basınç: çizgi / JSON `null`).
2. Daha sık okuma için bağlanmadan önce **Devir ve yakıt basıncını daha sık oku**: gaz bırakmanın ilk 2 sn'sinde rail varsa yalnız devir+rail okunur; kalan sürede MAP/MAF 4 turda bir (varsayılan: her turda 4 çekirdek kanal).
3. **Güdümlü testi başlat** (saat Mac'te tutulur; konuşma tarayıcıya bağlı).
4. İsteğe bağlı sabit rölantide **Derin taramayı başlat** (normal kayıt bekler; iptalde ELM sıfırlama zaman alabilir).
5. **Kaydı bitir ve ayır** → **Sadece veriler** (ZIP; menüden ayrı JSON/CSV) → Terminal'de Control+C.

| Süre | Etiket | Yönerge |
|---|---|---|
| 0–15 sn | `idle_baseline` | Rölanti |
| 15–25 sn | `hold_1800_2000` | 1.800–2.000 d/dk |
| 25–33 sn | `decel_dip_1` | Gazı tamamen bırakın |
| 33–38 sn | `snap_3000` | 2.800–3.000 d/dk |
| 38–50 sn | `decel_dip_2` | Gazı tamamen bırakın |
| 50–60 sn | `idle_final` | Son rölanti |

## Ölçüm ve yorum kuralları

- **Hız:** Hedef 15–25 Hz. Seri sorguda 25–35 ms/sorgu ile 4 kanal 100–140 ms (~7–10 Hz), 2 kanal ~14–20 Hz. Hızlı yanıt eki `1` yalnız ilk okumada tek çerçeve doğrulanan CAN sensörlerinde (hatada kaldırılır). Yavaş kanallar 10 tura dağıtılır.
- **Zaman:** `t_ms` Mac monoton saatinde yanıt bitiş anıdır (satırdaki sensörler farklı anlarda okunur); `guided_tests[].start_ms` başlangıcı tutar. Fazlar yönerge penceresidir; pedal ölçülmez.
- **Grafik:** Kesikli çizgi `805 d/dk` hedefi, `<780 d/dk` kırmızı nokta; rölanti odağı `680–940 d/dk`. MAP/MAF ve EGR ölçekleri bağımsızdır.
- **Basınç:** `0123` (gösterge, `0,1 bar/birim`) ve yedek `0122` (manifold ref., `0,00079 bar/birim`) `meta.rail_reference` ile ayrılır; aynı oturumda birleştirilmez. Doğrulanmamış bloklar bar/enjektör olarak yorumlanmaz.
- **Düşüş & rail:** Baz ≥5 geçerli rölanti örneğinin medyanı. Toparlanma: minimumdan sonra bazın `±10 d/dk` bandında ≥`500 ms` kalma (`>300 ms` boşluk sürekliliği bozar; doğrulanamazsa `null`). Düşüş içi en düşük rail aranır; en yakın gerçek rail ölçümü ≤`150 ms` ise işaretli farkla verilir (enterpolasyon yok).

## Okuma sınırları

Tüm taşımalar `obdlogger/protocol.py` izin listesini kullanır (serbest komut, arıza silme, güvenlik erişimi, yazma, aktüatör/rutin yok).

- **Başlatma & DTC:** `ATSP7 → ATSP6 → ATSP0` ile `0100`; `0120`, `0140`+ PID haritaları; başlıktan tek ECU; `03` kayıtlı (aktif garantisi değil) ve `07` bekleyen DTC.
- **BLE GATT:** JFIND/JF327 öncelikli; `FFF0`, `FFE0`, `18F0`, Nordic UART bildirim+yazma doğrulanır (yoksa durur).
- **29 bit Marelli:** Yalnız `18DA10F1` hedef / `18DAF110` filtre, ISO-TP `30 00 00`; hız bildiriliyorsa 0 olmalı (her araçta geçerli olmayabilir).
- **Normal derin tarama:** Standart okuma + kimlik + 254 yerel blok + 211 DID; pozitif bloklar ≥2 sn sonra tekrar okunur. `changed_byte_offsets` sıfır tabanlıdır (tek başına teşhis sağlamaz).
- **Gelişmiş tarama (tekil onay):** `0A`, `1902FF`, `1800FF00`, `1081`, `1003`, `1001`, `3E00`. Geçici oturumu etkileyebilir; onay yoksa açık sayılmaz; TesterPresent kullanır; çıkışta `1001`, filtre/akış sıfırlama ve ELM reset denenir (fiziksel kopmada garanti yok).

## AI paketi ve ses kaydı

**Test paketini indir** → `obd_ai_paketi.zip` (ses okuyabilen AI/ajana yüklenebilir).

| Dosya | İçerik |
|---|---|
| `ai_report.md` | Oturum, geçerlilik, DTC, faz istatistikleri, düşüşler, veri kalitesi, Marelli özeti, ses işaretleri, TR talimat |
| `ai_summary.json` | Makine okunur özet + pozitif Marelli ham baytları |
| `telemetry.csv` | Ham yanıtsız tablo (`t_s` sn; boş = ölçüm yok) |
| `obd_session.json` | Tam kayıt |
| `audio_N.*` | Ses kayıtları |
| `nace_karar.json` | İsteğe bağlı: `NACE_API_KEY` tanımlıysa Nace Drex Max v2.5 kararı (`test_gecerli`, `olagandisi_bulgu`, `insan_incelemesi`, `bulgu_alani`); yoksa pakete eklenmez |

- **Nace Drex (isteğe bağlı):** `export NACE_API_KEY="nace_sk_..."` yapıp paketi indirmek yeterli; anahtar yalnız sunucu tarafında okunur, rapora/pakete yazılmaz. Tek başına incelemek için: `python -m obdlogger.nace_review ai_summary.json --out nace_karar.json` (`--dry-run` API çağırmaz). Nace erişilemezse paket normal şekilde üretilir.
- **Otomatik kayıt:** Test onayıyla başlar/biter (başlamazsa atılır); mikrofon adı/kimliği rapora girmez; kablosuz gecikmeyle faz zamanları yaklaşıktır.
- **Harici kayıt & hizalama:** iPhone Ses Kayıtları → AirDrop → **Ses dosyası ekle**. Tarayıcıda 100 ms ses eğrisi devirle çapraz korele edilir (en az `%60` örtüşme; `r < 0,35` ise başlangıç boş; sentetik hata ~`0,1 sn`, rüzgâr/konuşma/fan bozabilir). Limit: en fazla 6 dosya, 60 MB/dosya (`m4a, mp3, wav, aac, webm, ogg, mp4, mov`).
- **Sınır:** Teşhis koymaz. Raporda VIN seri no maskelenir; tam JSON VIN içerebilir.

## Kayıt dosyaları ve gizlilik

`~/OBDLogger/sessions/<oturum>/` altında test, tarama ve bağlantı sonunda otomatik kaydedilir (ani güç kaybı son kısmı kaybettirebilir; yeni bağlantı yeni oturum açar):
- `obd_session.json` (`transient_summary` son test; öncekiler `guided_tests`, `previous_snapshots`), `audio_N.*`.
- `obd_session.csv` (okunmayan alan `null` + `raw` dışı; yanıtsız sorguda `null` + `raw_response`; `>` istemi yazılmaz).
- **Gizlilik:** Harici sunucuya gönderilmez. VIN/ECU ID içerebileceğinden ham kayıtları herkese açık repo/issue/ekran görüntüsüne koymayın.

## Geliştirme

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
node --test tests/*.test.js
```

ECU simülatörü yoktur; sabit bayt dizileri ayrıştırıcı testidir (uçtan uca doğrulama için fiziksel cihaz gerekir).

## Teknik kaynaklar

- [ELM Electronics ELM327 veri sayfası](https://www.elmelectronics.com/wp-content/uploads/2017/01/ELM327DS.pdf)
- [SAE J1979, PID 22 ve 23](https://law.resource.org/pub/us/cfr/ibr/005/sae.j1979.2002.pdf#page=67)
- [Bleak ve macOS izinleri](https://bleak.readthedocs.io/en/stable/backends/macos.html)
- [JFIND JF327 ürün bilgisi](https://www.jfindtech.com/jfind-jf327-bluetooth-obd2-scanner-diagnostic-tool/)
- [UDS teşhis oturumu servisleri](https://uds.readthedocs.io/en/latest/pages/knowledge_base/service.html)
- [CDC karbonmonoksit önlemleri](https://www.cdc.gov/carbon-monoxide/about/index.html)
