"""GTK 3 arayüz katmanı.

    app.py            → Gtk.Application, MainWindow'u açar           (ortak)
    main_window.py    → ana pencere, süreç/birim listesi              (KTT)
    charts.py         → canlı CPU/RAM grafiği, olay paneli            (KTT)
    limit_dialogs.py  → "Programı sınırlı başlat", "Sınır ayarla"     (NYS)
    dev_window.py     → main_window.py gelene kadar sade birim listesi (NYS, yedek)
    profile_panel.py  → profil seçici/düzenleyici, "geri al"          (FY)
"""
