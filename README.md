# Kur Saptama — Turizm Acenteleri & Kapalı Çarşı Kur Takip Uygulaması

Hem **Windows** hem **macOS** uyumlu masaüstü döviz kuru karşılaştırma uygulaması.

## Takip Edilen Kaynaklar
- **Kapalı Çarşı** (Referans piyasa — Altınkaynak / Doviz.com canlı alış & satış USD / EUR)
- **TCMB (Merkez Bankası)** (Resmi günlük XML — Döviz Satış / Efektif Satış USD / EUR)
- **Malitur (Bizim Kur)** (Kalıcı manuel giriş + rakip/marj/sıralama analizi)
- **SSC Tur** (USD / EUR)
- **Jolly Tur** (USD / EUR)
- **Touristica** (USD / EUR)
- **Tatilbudur** (USD / EUR)
- **Tatilsepeti** (USD / EUR)

## Özellikler
- **Paralel Canlı Kur Çekimi:** Tüm kaynakları aynı anda birkaç saniyede günceller.
- **Kapalı Çarşı Fark Analizi:** Her acentenin USD ve EUR kurunun Kapalı Çarşı satış kuruna göre TL ve % farkını, en düşük/en yüksek firmaları gösterir.
- **Tur Fiyatı Hesaplayıcı:** Girilen USD/EUR tur tutarının tüm firmalardaki TL karşılığını ve Kapalı Çarşı'ya göre maliyet farkını anında hesaplar.
- **Tek Tıkla WhatsApp / Metin Kopyalama:** Günlük paylaşım formatında tüm kurları panoya kopyalar.
- **Excel (CSV) Dışa Aktarım:** Türkçe Excel uyumlu (UTF-8 BOM, `;` ayraçlı) CSV dosyası oluşturur.
- **Tekil Yenileme & Manuel Kur Girişi:** Erişim sorunu veya özel ofis kuru durumlarında herhangi bir firmayı tekil yenileyebilir veya elle güncelleyebilirsiniz.
- **Yerel Geçmiş (SQLite) & Otomatik Yenileme:** Tüm çekimler yerel veritabanına kaydedilir (Windows: `%APPDATA%/KurSaptama`, macOS: `~/Library/Application Support/KurSaptama`).

## Kurulum ve Çalıştırma

### Windows
```powershell
python -m pip install --user -r requirements.txt
python main.py
```

### macOS
```bash
python3 -m pip install --user -r requirements.txt
python3 main.py
```

### Alternatif Çalıştırma Modları
- **Terminal / CLI özeti:** `python main.py --cli`
- **Yerel tarayıcı / iPhone modu:** `python main.py --web`

## iPhone & Dışarıdan (4G / 5G) Erişim
1. **Tek Tıkla Anlık Erişim (Mac veya Windows açıkken):**
   - Uygulamanın üst menüsünden **📱 iPhone** butonuna tıklayın.
   - **🚀 Dışarıdan Erişimi Başlat** butonuna basın → ekranda canlı `https://...` adresi ve **QR kod** oluşur.
   - İsterseniz aynı pencereden **PIN şifresi** belirleyebilirsiniz.
   - iPhone kamerasıyla QR kodu okutup Safari'de açın → **Paylaş → Ana Ekrana Ekle** diyerek tam ekran uygulama gibi kullanın.
   - *(Opsiyonel hız/kararlılık için Mac'te `brew install cloudflared` veya Windows'ta `winget install Cloudflare.cloudflared` kurarsanız uygulama otomatik olarak Cloudflare Tunnel kullanır.)*
2. **7/24 Bilgisayar Kapalıyken Erişim (Bulut Dağıtım):**
   - Proje klasöründeki `Dockerfile` ve `render.yaml` ile **Render.com** veya **Railway**'e yükleyerek Mac/PC kapalıyken bile iPhone'dan 7/24 erişebilirsiniz.

## Masaüstüne Kurulum
- **Windows:** `powershell -ExecutionPolicy Bypass -File install_windows_desktop.ps1` → Masaüstünde **Kur Saptama** kısayolu oluşturur.
- **macOS:** `chmod +x install_macos_desktop.sh && ./install_macos_desktop.sh` → Masaüstünde tıklanabilir **Kur Saptama.command** başlatıcısı oluşturur.

## Bağımsız Uygulama Olarak Paketleme
- **Windows (`.exe`):** `build_windows.bat` dosyasını çalıştırın → `dist\KurSaptama\KurSaptama.exe`
- **macOS (`.app`):** `chmod +x build_macos.sh && ./build_macos.sh` → `dist/KurSaptama.app`
