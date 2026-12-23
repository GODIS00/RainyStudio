"""Display text only. Stored actions, user profiles and device codes stay language independent."""
from PySide6.QtCore import QLibraryInfo, QTranslator, QLocale
from PySide6.QtWidgets import QWidget
from profiles import PROFILE, read_json
from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit

LANGS = ["Русский", "English", "Polski", "Deutsch", "Français", "Español", "Suomi", "Italiano"]
PREF = PROFILE.with_name("language.json")
try:
    LANG = read_json(PREF, 4096)["language"]
    if type(LANG) is not int or not 0 <= LANG < len(LANGS):
        LANG = 0
except (ValueError, KeyError, TypeError, OSError):
    # Not chosen yet: the language of Windows if it is one of these, else English.
    codes = ("ru", "en", "pl", "de", "fr", "es", "fi", "it")
    names = [name[:2] for name in QLocale.system().uiLanguages()]
    LANG = next((codes.index(name) for name in names if name in codes), 1)

TABLE = {}


def group(data):
    rows = [row.strip().split("|") for row in data.strip().splitlines()]
    for words in zip(*rows, strict=True):
        TABLE[words[0]] = words[LANG]


def tr(value):
    if not value:
        return value
    if value in TABLE:
        return TABLE[value]
    if value.startswith("Invalid keycode "):
        return tr("Invalid keycode") + value[len("Invalid keycode"):]
    if value.startswith("JSON > "):
        return tr("Invalid JSON") + " · " + value
    if "   ·   " in value:
        return "   ·   ".join(tr(part) for part in value.split("   ·   "))
    return value


def localize(root, previous=None):
    # Keep the original label on each control across repeated language changes.
    old = TABLE if previous is None else previous
    reverse = {value: key for key, value in old.items()}

    def update(widget, field, value, setter):
        if not value:
            return
        key = getattr(widget, field, None)
        if key is None or old.get(key, key) != value:
            key = value if value in old else reverse.get(value, value)
        setattr(widget, field, key)
        if key in TABLE:
            setter(tr(key))

    for widget in root.findChildren(QWidget):
        if isinstance(widget, (QAbstractButton, QLabel)):
            update(widget, "source_text", widget.text(), widget.setText)
        update(widget, "source_tip", widget.toolTip(), widget.setToolTip)
        update(widget, "source_access", widget.accessibleName(), widget.setAccessibleName)
        if isinstance(widget, QLineEdit):
            update(widget, "source_placeholder", widget.placeholderText(), widget.setPlaceholderText)
    return reverse


def install_locale(app):
    code = ("ru", "en", "pl", "de", "fr", "es", "fi", "it")[LANG]
    QLocale.setDefault(QLocale(code))
    previous = getattr(app, "_rainy_translator", None)
    if previous is not None:
        app.removeTranslator(previous)
        previous.deleteLater()
    translator = QTranslator(app)
    app._rainy_translator = translator
    if translator.load("qtbase_" + code, QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(translator)
    return translator

def flash_error(error):
    msg = str(error)
    for prefix, label in (("Unknown CRC", "Неизвестная прошивка"), ("Invalid image", "Повреждён образ прошивки"),
                          ("Write failed at packet", "Ошибка записи пакета"), ("Unexpected ACK", "Ошибка записи пакета"),
                          ("OTA error at", "Ошибка записи пакета"), ("Post-update CRC not confirmed", "Не удалось подтвердить CRC"),
                          ("Unrecognized firmware, stopping", "Неизвестная прошивка"),
                          ("Factory image needed", "Сначала выбери файл с сайта Wobkey"),
                          ("No factory V0111", "В этом файле нет заводской V0111")):
        if msg.startswith(prefix):
            return tr(label) + msg[len(prefix):]
    if msg.startswith(("Expected exactly", "Unexpected version", "USB device")):
        return tr("Ошибка USB") + " · Rainy 75 V0111 × 1"
    return msg.replace("<", "&lt;")




def select_language(index):
    global LANG
    LANG = index
    TABLE.clear()

    group("""
    Анимации|Раскраска|Клавиши|Сочетания|Настройки|Язык|Применить и перезапустить|Цвет акцента|Свой цвет…|Как подсветка клавиатуры|Синий|Шалфей|Лаванда|Терракота|Роза|Графит|Закрыть|Отмена|Сбросить приложение|Перезапусти приложение
    Effects|Colors|Keys|Shortcuts|Settings|Language|Apply and restart|Accent color|Custom color…|Match keyboard|Blue|Sage|Lavender|Clay|Rose|Graphite|Close|Cancel|Reset app|Restart the app
    Efekty|Kolory|Klawisze|Skróty|Ustawienia|Język|Zastosuj i uruchom ponownie|Kolor akcentu|Własny kolor…|Jak klawiatura|Niebieski|Szałwia|Lawenda|Terakota|Róża|Grafit|Zamknij|Anuluj|Resetuj aplikację|Uruchom aplikację ponownie
    Effekte|Farben|Tasten|Kürzel|Einstellungen|Sprache|Übernehmen und neu starten|Akzentfarbe|Eigene Farbe…|Wie Tastatur|Blau|Salbei|Lavendel|Terrakotta|Rosa|Graphit|Schließen|Abbrechen|App zurücksetzen|App neu starten
    Effets|Couleurs|Touches|Raccourcis|Paramètres|Langue|Appliquer et relancer|Couleur d’accent|Autre couleur…|Selon le clavier|Bleu|Sauge|Lavande|Argile|Rose|Graphite|Fermer|Annuler|Réinitialiser l’appli|Relancez l’application
    Efectos|Colores|Teclas|Atajos|Ajustes|Idioma|Aplicar y reiniciar|Color de acento|Otro color…|Como el teclado|Azul|Salvia|Lavanda|Arcilla|Rosa|Grafito|Cerrar|Cancelar|Restablecer app|Reinicia la aplicación
    Tehosteet|Värit|Näppäimet|Pikanäppäimet|Asetukset|Kieli|Käytä ja käynnistä uudelleen|Korostusväri|Oma väri…|Näppäimistön mukaan|Sininen|Salvia|Laventeli|Terrakotta|Ruusu|Grafiitti|Sulje|Peruuta|Nollaa sovellus|Käynnistä sovellus uudelleen
    Effetti|Colori|Tasti|Scorciatoie|Impostazioni|Lingua|Applica e riavvia|Colore principale|Colore personalizzato…|Come la tastiera|Blu|Salvia|Lavanda|Terracotta|Rosa|Grafite|Chiudi|Annulla|Ripristina app|Riavvia l’app
    """)
    group("""
    Прошивка|Заводская V0111|Установить|Я устанавливаю прошивку на свой страх и риск|Уже установлено|Запись не подтверждена|Установлено. CRC проверена.|Не отключай USB. Дождись проверки CRC.|Запись не начата. Проверь USB и режим Esc.
    Firmware|Factory V0111|Install|I install firmware at my own risk|Already installed|Write not verified|Installed. CRC verified.|Keep USB connected until CRC verification finishes.|Not started. Check USB and Esc mode.
    Firmware|Fabryczny V0111|Zainstaluj|Instaluję na własne ryzyko|Już zainstalowano|Zapis niepotwierdzony|Zainstalowano. CRC zgodne.|Nie odłączaj USB do końca kontroli CRC.|Nie rozpoczęto. Sprawdź USB i tryb Esc.
    Firmware|Original V0111|Installieren|Ich installiere die Firmware auf eigenes Risiko|Bereits installiert|Schreiben nicht bestätigt|Installiert. CRC geprüft.|USB bis zur CRC-Prüfung angeschlossen lassen.|Nicht gestartet. USB und Esc-Modus prüfen.
    Micrologiciel|Origine V0111|Installer|J’installe le micrologiciel à mes risques et périls|Déjà installé|Écriture non confirmée|Installé. CRC vérifié.|Gardez le câble USB branché jusqu’au contrôle CRC.|Pas de mise à jour. Vérifiez le câble USB et le mode Esc.
    Firmware|Original V0111|Instalar|Instalo el firmware bajo mi responsabilidad|Ya instalado|Escritura sin confirmar|Instalado. CRC verificado.|No desconectes el USB hasta que termine la verificación CRC.|No se inició. Comprueba el USB y el modo Esc.
    Laiteohjelmisto|Alkuperäinen V0111|Asenna|Asennan laiteohjelmiston omalla vastuullani|Jo asennettu|Kirjoitusta ei vahvistettu|Asennettu. CRC tarkistettu.|Pidä USB-kaapeli kytkettynä CRC-tarkistuksen loppuun asti.|Ei aloitettu. Tarkista USB ja Esc-tila.
    Firmware|Originale V0111|Installa|Installo il firmware a mio rischio|Già installato|Scrittura non verificata|Installato. CRC verificato.|Lascia il cavo USB collegato fino al termine della verifica CRC.|Operazione non avviata. Controlla USB e modalità Esc.
    """)
    group("""
    Только по кабелю. Не отключай питание до проверки CRC. При сбое клавиатура может перестать работать. Для восстановления может понадобиться программатор.|Настройки, профили и сочетания будут сброшены. Копия останется в папке приложения. Прошивка и раскладка не изменятся.
    USB cable only. Keep power connected until CRC verification finishes. A failed update can disable the keyboard. Recovery may require a hardware programmer.|Reset settings, profiles and shortcuts? A backup stays in the app folder. Firmware and key mappings will stay unchanged.
    Tylko przez kabel USB. Nie odłączaj zasilania do końca kontroli CRC. Awaria może unieruchomić klawiaturę. Odzyskanie może wymagać programatora.|Zresetować ustawienia, profile i skróty? Kopia pozostanie w folderze aplikacji. Firmware i układ klawiszy nie zmienią się.
    Nur per USB-Kabel. Bis zur CRC-Prüfung nicht trennen. Bei Fehlern kann die Tastatur ausfallen. Zur Wiederherstellung kann ein Programmiergerät nötig sein.|Einstellungen, Profile und Kürzel zurücksetzen? Eine Kopie bleibt im App-Ordner. Firmware und Belegung bleiben erhalten.
    Câble USB uniquement. Ne débranchez rien avant la fin du contrôle CRC. Une erreur peut bloquer le clavier. Un programmateur peut être nécessaire pour le réparer.|Réinitialiser les paramètres, profils et raccourcis ? Une copie restera dans le dossier de l’appli. Le micrologiciel et les touches ne changeront pas.
    Solo por cable USB. No desconectes la alimentación hasta verificar el CRC. Un fallo puede inutilizar el teclado. La recuperación puede requerir un programador.|¿Restablecer ajustes, perfiles y atajos? La copia se guardará en la carpeta de la app. Se conservarán el firmware y la asignación de teclas.
    Vain USB-kaapelilla. Älä katkaise virtaa ennen CRC-tarkistuksen päättymistä. Epäonnistunut päivitys voi estää näppäimistön toiminnan. Palautus voi vaatia ohjelmointilaitteen.|Nollataanko asetukset, profiilit ja pikanäppäimet? Varmuuskopio jää sovelluskansioon. Laiteohjelmisto ja näppäinmääritykset säilyvät.
    Solo via cavo USB. Non scollegare l’alimentazione fino al termine della verifica CRC. Se l’aggiornamento fallisce, la tastiera potrebbe smettere di funzionare. Per ripristinarla potrebbe servire un programmatore hardware.|Ripristinare impostazioni, profili e scorciatoie? Una copia resterà nella cartella dell’app. Firmware e assegnazioni dei tasti rimarranno invariati.
    """)
    group("""
    Поиск эффекта|САМИ ПО СЕБЕ|ОТ НАЖАТИЙ|С ПК · ПЕРЕЛИВЫ|С ПК · ЖИВЫЕ|С ПК · НА НАЖАТИЯ|С ПК · МУЗЫКА|С ПК · СИСТЕМА|Яркость|Оттенок|Сбросить|ЦВЕТА|Готовые палитры|Запустить на клавиатуре|Остановить|Превью на ПК|● кадр подтверждён|● вживую с клавиатуры|Штатный режим|Анимация с ПК|○  Нет связи|Штатный эффект применяется сразу. Превью показывает подсветку клавиатуры.
    Find effect|AUTOMATIC|REACTIVE|PC · FLOW|PC · MOTION|PC · KEYPRESS|PC · MUSIC|PC · SYSTEM|Brightness|Hue|Reset|COLORS|Palettes|Start on keyboard|Stop|PC preview|● Frame confirmed|● Live keyboard|Built-in|PC effect|○  Offline|Changes apply immediately. Preview shows the keyboard lighting.
    Szukaj efektu|AUTOMATYCZNE|REAKTYWNE|PC · FALE|PC · RUCH|PC · KLAWISZE|PC · MUZYKA|PC · SYSTEM|Jasność|Odcień|Resetuj|KOLORY|Palety|Uruchom na klawiaturze|Zatrzymaj|Podgląd PC|● Potwierdzono|● Na żywo|Wbudowany|Efekt z PC|○  Brak łącza|Zmiany działają od razu. Podgląd pokazuje podświetlenie klawiatury.
    Effekt suchen|AUTOMATISCH|REAKTIV|PC · VERLAUF|PC · BEWEGUNG|PC · TASTEN|PC · MUSIK|PC · SYSTEM|Helligkeit|Farbton|Zurücksetzen|FARBEN|Paletten|Auf Tastatur starten|Stopp|PC-Vorschau|● Bild bestätigt|● Live-Ansicht|Integriert|PC-Effekt|○  Offline|Änderungen wirken sofort. Die Vorschau zeigt die Tastaturbeleuchtung.
    Rechercher|AUTOMATIQUE|RÉACTIF|PC · DÉGRADÉS|PC · MOUVEMENT|PC · FRAPPE|PC · MUSIQUE|PC · SYSTÈME|Luminosité|Teinte|Réinitialiser|COULEURS|Palettes|Lancer sur le clavier|Arrêter|Aperçu PC|● Image reçue|● En direct|Intégré|Effet PC|○  Hors ligne|Les changements sont immédiats. L’aperçu montre l’éclairage du clavier.
    Buscar efecto|AUTOMÁTICOS|REACTIVOS|PC · FLUJO|PC · MOVIMIENTO|PC · PULSACIÓN|PC · MÚSICA|PC · SISTEMA|Brillo|Tono|Restablecer|COLORES|Paletas|Iniciar en el teclado|Detener|Vista previa|● Cuadro recibido|● En directo|Integrado|Efecto de PC|○  Sin conexión|Los cambios se aplican al instante. La vista previa muestra la luz del teclado.
    Etsi tehoste|AUTOMAATTISET|REAGOIVAT|PC · VIRTAUS|PC · LIIKE|PC · PAINALLUKSET|PC · MUSIIKKI|PC · JÄRJESTELMÄ|Kirkkaus|Sävy|Nollaa|VÄRIT|Paletit|Käynnistä näppäimistöllä|Pysäytä|Esikatselu PC:llä|● Kuva vahvistettu|● Näppäimistö reaaliajassa|Sisäinen|PC-tehoste|○  Ei yhteyttä|Muutokset tulevat voimaan heti. Esikatselu näyttää näppäimistön valaistuksen.
    Cerca effetto|AUTOMATICI|REATTIVI|PC · FLUSSO|PC · MOVIMENTO|PC · PRESSIONE TASTI|PC · MUSICA|PC · SISTEMA|Luminosità|Tonalità|Ripristina|COLORI|Tavolozze|Avvia sulla tastiera|Ferma|Anteprima sul PC|● Fotogramma confermato|● Tastiera in diretta|Integrato|Effetto PC|○  Disconnessa|Le modifiche sono immediate. L’anteprima mostra l’illuminazione della tastiera.
    """)
    group("""
    Выключено|Волна|Вихрь|Потоки|Перелив|Дыхание|Импульс|Затухание|Рябь|Лазер|Звёзды|Мозаика|Каскад|Крылья|Метеор|Дождь|Сканер|Отклик|Орбита
    Off|Wave|Vortex|Streams|Shift|Breathing|Pulse|Fade|Ripple|Laser|Stars|Mosaic|Cascade|Wings|Meteor|Rain|Scanner|Response|Orbit
    Wyłączone|Fala|Wir|Strumienie|Przejście|Oddech|Impuls|Wygaszanie|Kręgi|Laser|Gwiazdy|Mozaika|Kaskada|Skrzydła|Meteor|Deszcz|Skaner|Reakcja|Orbita
    Aus|Welle|Wirbel|Ströme|Wechsel|Atmen|Impuls|Ausblenden|Kräuselung|Laser|Sterne|Mosaik|Kaskade|Flügel|Meteor|Regen|Scanner|Reaktion|Umlaufbahn
    Éteint|Vague|Tourbillon|Flux|Variation|Respiration|Impulsion|Fondu|Ondes|Laser|Étoiles|Mosaïque|Cascade|Ailes|Météore|Pluie|Balayage|Réaction|Orbite
    Apagado|Ola|Remolino|Flujos|Transición|Respiración|Impulso|Fundido|Ondas|Láser|Estrellas|Mosaico|Cascada|Alas|Meteoro|Lluvia|Escáner|Reacción|Órbita
    Pois|Aalto|Pyörre|Virrat|Vaihto|Hengitys|Syke|Häivytys|Väreily|Laser|Tähdet|Mosaiikki|Putous|Siivet|Meteori|Sade|Skanneri|Vaste|Kiertorata
    Spento|Onda|Vortice|Flussi|Scorrimento|Respiro|Impulso|Dissolvenza|Increspature|Laser|Stelle|Mosaico|Cascata|Ali|Meteora|Pioggia|Scanner|Risposta|Orbita
    """)
    group("""
    Свой градиент|Радуга|Дыхание раскраски|Северное сияние|Плазма|Спираль|Радар|Пульс|Мигалка|Стробоскоп|Огонь|Матрица|Капли|Звёздное небо|Конфетти|Кометы|Фейерверк|Лава-лампа|Змейка|Игра «Жизнь»|Глитч|Всплеск|След|Крест|Тепловая карта|Радужный набор|Эквалайзер|Басы|Бегущая громкость|Нагрузка ПК|Двойная спираль|Блики воды|Прыгучие огни|Разряд
    Custom gradient|Rainbow|Breathing colors|Aurora|Plasma|Spiral|Radar|Heartbeat|Beacon|Strobe|Fire|Matrix|Drops|Starry sky|Confetti|Comets|Fireworks|Lava lamp|Snake|Game of Life|Glitch|Splash|Trail|Cross|Heat map|Rainbow typing|Equalizer|Bass|Volume meter|PC load|Double helix|Water glints|Bouncing lights|Discharge
    Własny gradient|Tęcza|Oddech kolorów|Zorza|Plazma|Spirala|Radar|Puls|Syrena|Stroboskop|Ogień|Matryca|Krople|Gwiaździste niebo|Konfetti|Komety|Fajerwerki|Lampa lawa|Wąż|Gra w życie|Zakłócenia|Rozbryzg|Ślad|Krzyż|Mapa ciepła|Tęczowe pisanie|Korektor|Bas|Głośność|Obciążenie PC|Podwójna helisa|Blask wody|Skaczące światła|Wyładowanie
    Farbverlauf|Regenbogen|Atmende Farben|Polarlicht|Plasma|Spirale|Radar|Puls|Blaulicht|Stroboskop|Feuer|Matrix|Tropfen|Sternenhimmel|Konfetti|Kometen|Feuerwerk|Lavalampe|Schlange|Spiel des Lebens|Störung|Spritzer|Spur|Kreuz|Wärmekarte|Bunte Eingabe|Equalizer|Bass|Lautstärke|PC-Auslastung|Doppelhelix|Wasserreflexe|Hüpfende Lichter|Entladung
    Dégradé libre|Arc-en-ciel|Souffle coloré|Aurore boréale|Plasma|Spirale|Radar|Pouls|Gyrophare|Stroboscope|Feu|Matrice|Gouttes|Ciel étoilé|Confettis|Comètes|Feu d’artifice|Lampe à lave|Serpent|Jeu de la vie|Parasites|Éclaboussure|Traînée|Croix|Carte thermique|Frappe colorée|Égaliseur|Basses|Niveau sonore|Charge PC|Double hélice|Reflets sur l’eau|Rebonds|Décharge
    Degradado libre|Arcoíris|Pulso de color|Aurora boreal|Plasma|Espiral|Radar|Latido|Sirena|Estroboscopio|Fuego|Matriz|Gotas|Cielo estrellado|Confeti|Cometas|Fuegos artificiales|Lámpara de lava|Serpiente|Juego de la vida|Interferencia|Salpicadura|Rastro|Cruz|Mapa de calor|Teclas arcoíris|Ecualizador|Graves|Volumen|Carga del PC|Doble hélice|Reflejos del agua|Luces saltarinas|Descarga
    Oma liukuväri|Sateenkaari|Hengittävät värit|Revontulet|Plasma|Spiraali|Tutka|Sydämensyke|Hälytysvalo|Strobo|Tuli|Matriisi|Pisarat|Tähtitaivas|Konfetti|Komeetat|Ilotulitus|Laavalamppu|Mato|Elämän peli|Häiriö|Roiske|Jälki|Risti|Lämpökartta|Sateenkaarikirjoitus|Taajuuskorjain|Basso|Äänitaso|PC:n kuormitus|Kaksoiskierre|Veden välke|Pomppivat valot|Purkaus
    Sfumatura personale|Arcobaleno|Respiro a colori|Aurora|Plasma|Spirale|Radar|Battito|Lampeggiante|Stroboscopio|Fuoco|Matrice|Gocce|Cielo stellato|Coriandoli|Comete|Fuochi d’artificio|Lampada di lava|Serpente|Gioco della vita|Disturbo|Schizzo|Scia|Croce|Mappa termica|Digitazione arcobaleno|Equalizzatore|Bassi|Livello audio|Carico PC|Doppia elica|Riflessi d’acqua|Luci rimbalzanti|Scarica
    """)
    group("""
    Кисть|Выделение|Градиент|Ластик|Стрелки|Цифры|Все|Снять|Залить всё|Залить выбор|Цвет|Профили|+  Сохранить|Применять при рисовании|Возвращать после подключения|Запускать вместе с Windows|Штатные эффекты|Применить|Сохранить|Открыть|Отменить|Повторить|Открыть редактор|Применить профиль|Выход
    Brush|Select|Gradient|Eraser|Arrows|Digits|All|Clear|Fill all|Fill selection|Color|Profiles|+  Save|Apply while painting|Restore on connection|Start with Windows|Built-in effects|Apply|Save|Open|Undo|Redo|Open editor|Apply profile|Exit
    Pędzel|Zaznacz|Gradient|Gumka|Strzałki|Cyfry|Wszystko|Odznacz|Wypełnij|Wypełnij wybór|Kolor|Profile|+  Zapisz|Stosuj podczas malowania|Przywróć po podłączeniu|Uruchom z Windows|Efekty fabryczne|Zastosuj|Zapisz|Otwórz|Cofnij|Ponów|Otwórz edytor|Zastosuj profil|Wyjdź
    Pinsel|Auswahl|Verlauf|Radierer|Pfeile|Ziffern|Alle|Lösen|Alle füllen|Auswahl füllen|Farbe|Profile|+  Speichern|Beim Malen anwenden|Bei Verbindung laden|Mit Windows starten|Geräteeffekte|Anwenden|Speichern|Öffnen|Zurück|Wiederholen|Editor öffnen|Profil anwenden|Beenden
    Pinceau|Sélection|Dégradé|Gomme|Flèches|Chiffres|Tout|Effacer|Remplir|Remplir sélection|Couleur|Profils|+  Enregistrer|Appliquer en dessinant|Restaurer à la connexion|Démarrer avec Windows|Effets intégrés|Appliquer|Enregistrer|Ouvrir|Annuler|Rétablir|Ouvrir l’éditeur|Appliquer le profil|Quitter
    Pincel|Selección|Degradado|Goma|Flechas|Cifras|Todo|Quitar|Rellenar|Rellenar selección|Color|Perfiles|+  Guardar|Aplicar al pintar|Restaurar al conectar|Iniciar con Windows|Efectos integrados|Aplicar|Guardar|Abrir|Deshacer|Rehacer|Abrir editor|Aplicar perfil|Salir
    Sivellin|Valitse|Liukuväri|Pyyhekumi|Nuolet|Numerot|Kaikki|Tyhjennä|Täytä kaikki|Täytä valinta|Väri|Profiilit|+  Tallenna|Käytä maalatessa|Palauta yhdistettäessä|Käynnistä Windowsin mukana|Sisäiset tehosteet|Käytä|Tallenna|Avaa|Kumoa|Tee uudelleen|Avaa muokkain|Käytä profiilia|Lopeta
    Pennello|Seleziona|Sfumatura|Gomma|Frecce|Cifre|Tutti|Deseleziona|Riempi tutto|Riempi selezione|Colore|Profili|+  Salva|Applica mentre colori|Ripristina alla connessione|Avvia con Windows|Effetti integrati|Applica|Salva|Apri|Annulla|Ripeti|Apri editor|Applica profilo|Esci
    """)
    group("""
    Основной слой|Слой Fn|Обновить|Вернуть всё как было|ВЫБРАНО|Нажать на клавиатуре|По умолчанию|Поиск действия: громкость, F13, копировать…|Вместе с|правые|Буквы|Цифры и знаки|Управление|Модификаторы|Цифровой блок|Мультимедиа|Система|Браузер|Мышь|Языки|Слои|Подсветка|Подключение|Без действия
    Base layer|Fn layer|Refresh|Restore mappings|SELECTION|Press a key|Default|Find action…|With|Right|Letters|Numbers|Controls|Modifiers|Numpad|Media|System|Browser|Mouse|Languages|Layers|Lighting|Connection|None
    Podstawowa|Warstwa Fn|Odśwież|Przywróć układ|WYBÓR|Naciśnij klawisz|Domyślnie|Szukaj akcji…|Razem z|Prawe|Litery|Cyfry i znaki|Sterowanie|Modyfikatory|Numeryczne|Media|System|Przeglądarka|Mysz|Języki|Warstwy|Podświetlenie|Łączność|Brak
    Basis|Fn-Ebene|Aktualisieren|Belegung laden|AUSWAHL|Taste drücken|Standard|Aktion suchen…|Mit|Rechts|Buchstaben|Zeichen|Steuerung|Modifikatoren|Nummernblock|Medien|System|Browser|Maus|Sprachen|Ebenen|Licht|Verbindung|Keine
    Base|Niveau Fn|Actualiser|Rétablir les touches|SÉLECTION|Appuyer sur une touche|Par défaut|Chercher une action…|Avec|Droite|Lettres|Symboles|Commandes|Modificateurs|Pavé num.|Média|Système|Navigateur|Souris|Langues|Niveaux|Éclairage|Connexion|Aucune
    Base|Capa Fn|Actualizar|Restaurar teclas|SELECCIÓN|Pulsar una tecla|Por defecto|Buscar acción…|Con|Derecha|Letras|Símbolos|Controles|Modificadores|Teclado num.|Medios|Sistema|Navegador|Ratón|Idiomas|Capas|Luz|Conexión|Ninguna
    Perustaso|Fn-taso|Päivitä|Palauta määritykset|VALINTA|Paina näppäintä|Oletus|Etsi toiminto…|Yhdessä|Oikea|Kirjaimet|Numerot|Ohjaus|Muuntonäppäimet|Numeronäppäimistö|Media|Järjestelmä|Selain|Hiiri|Kielet|Tasot|Valaistus|Yhteys|Ei mitään
    Livello base|Livello Fn|Aggiorna|Ripristina tasti|SELEZIONE|Premi un tasto|Predefinito|Cerca azione…|Con|Destro|Lettere|Numeri|Controlli|Modificatori|Tastierino|Media|Sistema|Browser|Mouse|Lingue|Livelli|Illuminazione|Connessione|Nessuno
    """)
    group("""
    Горячие клавиши|Нажми сочетание|Показать редактор|Применить рисунок|Эффект|Профиль|В РЕДАКТОРЕ|Сохранить сочетания|Сочетания сохранены|Чтобы удалить сочетание, очисти поле и сохрани изменения.|Сочетания работают и в трее. Используй Ctrl или Alt с буквой, цифрой, Num 0–9 либо F1–F12.
    Global shortcuts|Press shortcut|Show editor|Apply drawing|Effect|Profile|IN THE EDITOR|Save shortcuts|Shortcuts saved|Clear a field and save to remove a shortcut.|Works in the tray. Use Ctrl or Alt with a letter, digit, numpad key or F1–F12.
    Skróty globalne|Naciśnij skrót|Pokaż edytor|Zastosuj kolory|Efekt|Profil|W EDYTORZE|Zapisz skróty|Zapisano skróty|Aby usunąć skrót, wyczyść pole i zapisz.|Działają w tle. Użyj Ctrl lub Alt z literą, cyfrą, Num 0–9 lub F1–F12.
    Globale Kürzel|Kürzel drücken|Editor öffnen|Farben anwenden|Effekt|Profil|IM EDITOR|Kürzel speichern|Gespeichert|Zum Löschen Feld leeren und speichern.|Auch im Infobereich aktiv. Strg oder Alt mit Buchstabe, Ziffer, Num 0–9 oder F1–F12.
    Raccourcis globaux|Saisir les touches|Afficher l’éditeur|Appliquer le motif|Effet|Profil|DANS L’ÉDITEUR|Enregistrer|Raccourcis enregistrés|Videz le champ et enregistrez pour supprimer un raccourci.|Actifs en arrière-plan. Utilisez Ctrl ou Alt avec une lettre, un chiffre, Num 0–9 ou F1–F12.
    Atajos globales|Pulsa el atajo|Mostrar editor|Aplicar diseño|Efecto|Perfil|EN EL EDITOR|Guardar atajos|Atajos guardados|Borra el campo y guarda para eliminar el atajo.|Funcionan en segundo plano. Usa Ctrl o Alt con una letra, cifra, Num 0–9 o F1–F12.
    Yleiset pikanäppäimet|Paina yhdistelmää|Näytä muokkain|Käytä väritystä|Tehoste|Profiili|MUOKKAIMESSA|Tallenna pikanäppäimet|Pikanäppäimet tallennettu|Poista pikanäppäin tyhjentämällä kenttä ja tallentamalla.|Toimii myös ilmoitusalueella. Yhdistä Ctrl tai Alt kirjaimeen, numeroon, numeronäppäimistön numeroon tai F1–F12-näppäimeen.
    Scorciatoie globali|Premi la combinazione|Mostra editor|Applica disegno|Effetto|Profilo|NELL’EDITOR|Salva scorciatoie|Scorciatoie salvate|Svuota il campo e salva per eliminare una scorciatoia.|Funzionano anche nell’area di notifica. Usa Ctrl o Alt con lettere, cifre, numeri del tastierino o F1–F12.
    """)
    group("""
    Рисунок|Скорость|Направление|Размер|В обратную сторону|Насыщенность|Ритм|Глубина|Волнистость|Ширина ленты|Фон|Масштаб|Рукава|Закрутка|Против часовой|Шлейф|Сетка колец|Цели|Ширина|Ударов в минуту|Волной от центра|Частота|Длина вспышки|Цвета по кругу|Высота|Плотность|Размер кругов|Все цвета радуги|Капель|Цвет еды|Сила помех|Размер волны|Время затухания|Память|Подсвечивать нетронутые|Вспышка|Вид|Чувствительность|Пики|Волна от центра|Толщина|Витки|Блики|Огни|Свечение
    Pattern|Speed|Direction|Size|Reverse|Saturation|Rhythm|Depth|Waves|Band width|Background|Scale|Arms|Twist|Counterclockwise|Trail|Ring grid|Targets|Width|BPM|Outward wave|Frequency|Flash time|Cycle colors|Height|Density|Ring size|Full rainbow|Drops|Food color|Noise|Wave size|Fade time|Memory|Light unused keys|Flash|Style|Sensitivity|Peaks|Center wave|Thickness|Turns|Highlights|Lights|Glow
    Wzór|Szybkość|Kierunek|Rozmiar|Odwróć|Nasycenie|Rytm|Głębia|Fale|Szerokość pasma|Tło|Skala|Ramiona|Skręt|W lewo|Ślad|Siatka|Cele|Szerokość|BPM|Fala od środka|Częstotliwość|Czas błysku|Cykl kolorów|Wysokość|Gęstość|Rozmiar kół|Pełna tęcza|Krople|Kolor jedzenia|Szum|Rozmiar fali|Zanikanie|Pamięć|Podświetl nieużywane|Błysk|Styl|Czułość|Szczyty|Fala ze środka|Grubość|Zwoje|Odblaski|Światła|Blask
    Muster|Tempo|Richtung|Größe|Umkehren|Sättigung|Rhythmus|Tiefe|Wellen|Bandbreite|Hintergrund|Skala|Arme|Drehung|Gegen Uhrzeigersinn|Spur|Ringgitter|Ziele|Breite|BPM|Nach außen|Frequenz|Blitzdauer|Farbwechsel|Höhe|Dichte|Ringgröße|Alle Farben|Tropfen|Futterfarbe|Störung|Wellengröße|Abklingzeit|Speicher|Unbenutzte beleuchten|Blitz|Stil|Empfindlichkeit|Spitzen|Aus der Mitte|Dicke|Windungen|Reflexe|Lichter|Leuchten
    Motif|Vitesse|Direction|Taille|Inverser|Saturation|Rythme|Profondeur|Ondulation|Largeur de bande|Fond|Échelle|Bras|Rotation|Sens inverse|Traînée|Grille|Cibles|Largeur|BPM|Vers l’extérieur|Fréquence|Durée du flash|Cycle de couleurs|Hauteur|Densité|Taille des cercles|Arc-en-ciel complet|Gouttes|Couleur du fruit|Bruit|Taille de vague|Durée du fondu|Mémoire|Éclairer les autres|Flash|Style|Sensibilité|Pics|Depuis le centre|Épaisseur|Tours|Reflets|Lumières|Lueur
    Patrón|Velocidad|Dirección|Tamaño|Invertir|Saturación|Ritmo|Profundidad|Ondulación|Ancho de banda|Fondo|Escala|Brazos|Giro|Antihorario|Rastro|Anillos|Objetivos|Ancho|BPM|Hacia fuera|Frecuencia|Duración del flash|Ciclo de colores|Altura|Densidad|Tamaño de aros|Arcoíris completo|Gotas|Color de comida|Ruido|Tamaño de ola|Duración|Memoria|Iluminar sin usar|Flash|Estilo|Sensibilidad|Picos|Desde el centro|Grosor|Vueltas|Reflejos|Luces|Resplandor
    Kuvio|Nopeus|Suunta|Koko|Käänteinen|Kylläisyys|Rytmi|Syvyys|Aallot|Raidan leveys|Tausta|Mittakaava|Sakarat|Kierre|Vastapäivään|Jälki|Rengasruudukko|Kohteet|Leveys|BPM|Aalto ulospäin|Taajuus|Välähdyksen kesto|Kierrätä värejä|Korkeus|Tiheys|Renkaan koko|Koko sateenkaari|Pisarat|Ruoan väri|Kohina|Aallon koko|Häivytysaika|Muisti|Valaise käyttämättömät|Välähdys|Tyyli|Herkkyys|Huiput|Keskiaalto|Paksuus|Kierrokset|Heijastukset|Valot|Hohto
    Motivo|Velocità|Direzione|Dimensione|Inverti|Saturazione|Ritmo|Profondità|Onde|Larghezza banda|Sfondo|Scala|Bracci|Torsione|Antiorario|Scia|Griglia ad anelli|Bersagli|Larghezza|BPM|Onda verso l’esterno|Frequenza|Durata lampo|Alterna colori|Altezza|Densità|Dimensione anello|Arcobaleno completo|Gocce|Colore del cibo|Rumore|Dimensione onda|Durata dissolvenza|Memoria|Illumina tasti inutilizzati|Lampo|Stile|Sensibilità|Picchi|Onda centrale|Spessore|Giri|Riflessi|Luci|Bagliore
    """)
    group("""
    Полосы|Круги|Мерцание|Статично|Вся сразу|Плавно|Сердцебиение|Мигание|Горизонтально|Вертикально|Половинки|Ряды|По кругу|Красная|Жёлтая|Белая|Палитра по кругу|Случайный|По месту|Снизу|Из центра|Цвет по частоте|Полоски|Заливка процессором
    Bands|Rings|Twinkle|Static|All|Smooth|Heartbeat|Blink|Horizontal|Vertical|Halves|Rows|Cycle|Red|Yellow|White|Palette loop|Random|Position|Bottom|Center|By frequency|Bars|CPU fill
    Pasy|Koła|Migotanie|Stały|Całość|Płynnie|Serce|Miganie|Poziomo|Pionowo|Połówki|Rzędy|Cykl|Czerwona|Żółta|Biała|Cykl palety|Losowo|Pozycja|Od dołu|Od środka|Według tonu|Słupki|CPU
    Streifen|Ringe|Funkeln|Statisch|Alle|Sanft|Herzschlag|Blinken|Horizontal|Vertikal|Hälften|Reihen|Zyklus|Rot|Gelb|Weiß|Farbschleife|Zufall|Position|Unten|Mitte|Nach Frequenz|Balken|CPU-Füllung
    Bandes|Cercles|Scintiller|Fixe|Tout|Doux|Battement|Clignoter|Horizontal|Vertical|Moitiés|Rangées|Cycle|Rouge|Jaune|Blanc|Palette|Aléatoire|Position|Du bas|Du centre|Par fréquence|Barres|CPU
    Franjas|Aros|Brillo|Fijo|Todo|Suave|Latido|Parpadeo|Horizontal|Vertical|Mitades|Filas|Ciclo|Rojo|Amarillo|Blanco|Ciclo de paleta|Aleatorio|Posición|Abajo|Centro|Por frecuencia|Barras|CPU
    Raidat|Renkaat|Tuike|Kiinteä|Kaikki|Pehmeä|Syke|Vilkku|Vaaka|Pysty|Puolikkaat|Rivit|Kierto|Punainen|Keltainen|Valkoinen|Palettikierto|Satunnainen|Sijainti|Alhaalla|Keskellä|Taajuuden mukaan|Palkit|CPU-täyttö
    Bande|Anelli|Scintillio|Statico|Tutti|Fluido|Battito|Lampeggio|Orizzontale|Verticale|Metà|Righe|Ciclo|Rosso|Giallo|Bianco|Ciclo tavolozza|Casuale|Posizione|In basso|Centro|Per frequenza|Barre|Riempimento CPU
    """)
    group("""
    Бирюзовые клавиши системные. Изменение требует подтверждения. Fn защищена.|Проведи по клавишам, чтобы покрасить. Правая кнопка берёт цвет.|Выдели рамкой. Ctrl добавляет и убирает отдельные клавиши. Esc снимает выделение.|Выбери два цвета справа. Проведи от начала к концу градиента.|Проведи по клавишам, чтобы выключить их подсветку.|←  Влево|Вправо  →|Громкость +|Громкость −|Проверить подключение|Свернуть|Развернуть|Восстановить
    Teal system keys require confirmation. Fn is locked.|Drag to paint. Right-click to sample.|Drag to select. Ctrl toggles keys. Esc clears.|Choose two colors, then drag to set the gradient.|Drag to turn keys off.|← Left|Right →|Volume +|Volume −|Check connection|Minimize|Maximize|Restore
    Turkusowe klawisze wymagają potwierdzenia. Fn jest chroniony.|Przeciągnij, aby malować. Prawy przycisk pobiera kolor.|Zaznacz myszą. Ctrl zmienia wybór. Esc czyści.|Wybierz dwa kolory i przeciągnij.|Przeciągnij, aby zgasić klawisze.|← Lewo|Prawo →|Głośność +|Głośność −|Sprawdź połączenie|Minimalizuj|Maksymalizuj|Przywróć
    Türkise Tasten erfordern Bestätigung. Fn ist gesperrt.|Zum Malen ziehen. Rechtsklick nimmt die Farbe auf.|Zum Auswählen ziehen. Strg schaltet um. Esc löscht die Auswahl.|Zwei Farben wählen und ziehen.|Zum Ausschalten ziehen.|← Links|Rechts →|Lautstärke +|Lautstärke −|Verbindung prüfen|Minimieren|Maximieren|Wiederherstellen
    Confirmez les touches turquoise. Fn est verrouillée.|Glissez pour peindre. Clic droit pour prélever une couleur.|Glissez pour sélectionner. Ctrl inverse. Échap efface la sélection.|Choisissez deux couleurs et glissez.|Glissez pour éteindre les touches.|← Gauche|Droite →|Volume +|Volume −|Vérifier la connexion|Réduire|Agrandir|Restaurer
    Confirma los cambios en teclas turquesa. Fn está protegida.|Arrastra para pintar. Clic derecho para copiar el color.|Arrastra para seleccionar. Ctrl alterna. Esc borra la selección.|Elige dos colores y arrastra.|Arrastra para apagar las teclas.|← Izquierda|Derecha →|Volumen +|Volumen −|Comprobar conexión|Minimizar|Maximizar|Restaurar
    Turkoosit järjestelmänäppäimet vaativat vahvistuksen. Fn on lukittu.|Maalaa vetämällä. Poimi väri hiiren oikealla painikkeella.|Valitse vetämällä. Ctrl vaihtaa valintaa. Esc tyhjentää.|Valitse kaksi väriä ja vedä liukuväri.|Sammuta näppäimet vetämällä.|← Vasemmalle|Oikealle →|Äänenvoimakkuus +|Äänenvoimakkuus −|Tarkista yhteys|Pienennä|Suurenna|Palauta
    I tasti di sistema turchesi richiedono conferma. Fn è bloccato.|Trascina per colorare. Clic destro per prelevare il colore.|Trascina per selezionare. Ctrl aggiunge o rimuove tasti. Esc deseleziona.|Scegli due colori e trascina per creare la sfumatura.|Trascina per spegnere i tasti.|← Sinistra|Destra →|Volume +|Volume −|Verifica connessione|Riduci a icona|Ingrandisci|Ripristina
    """)
    group("""
    Сочетание|Действие|Для работы оставь приложение открытым.|Изменения не применены.|Занятые или неподдерживаемые сочетания|Клавиатура подключена|Цвета применены|Связь восстановлена, последний профиль возвращён|Штатные эффекты включены|Раскладка прочитана с клавиатуры|Назначение записано в клавиатуру и проверено|Подсветка выключена|Проверяю связь…|Обмен с клавиатурой…|Системная клавиша|Раскладка|Вернуть все клавиши обоих слоёв к сохранённой раскладке?
    Shortcut|Action|Keep the app running for this effect.|Changes not applied.|Unavailable shortcuts|Keyboard connected|Colors applied|Reconnected, profile restored|Built-in effects enabled|Keymap loaded|Assignment saved and verified|Lighting off|Connecting…|Syncing…|System key|Layout|Restore all saved keys on both layers?
    Skrót|Akcja|Pozostaw aplikację włączoną.|Nie zastosowano zmian.|Niedostępne skróty|Podłączono klawiaturę|Zastosowano kolory|Przywrócono profil|Efekty fabryczne włączone|Wczytano układ|Przypisanie zapisane|Podświetlenie wyłączone|Łączenie…|Synchronizacja…|Klawisz systemowy|Układ|Przywrócić klawisze na obu warstwach?
    Kürzel|Aktion|App für diesen Effekt geöffnet lassen.|Nicht übernommen.|Nicht verfügbare Kürzel|Tastatur verbunden|Farben übernommen|Profil geladen|Geräteeffekte aktiv|Belegung geladen|Belegung geprüft|Licht aus|Verbinden…|Datenabgleich…|Systemtaste|Belegung|Alle Tasten beider Ebenen wiederherstellen?
    Raccourci|Action|Laissez l’application ouverte.|Modifications refusées.|Raccourcis indisponibles|Clavier connecté|Couleurs appliquées|Profil restauré|Effets intégrés actifs|Touches chargées|Touche enregistrée et vérifiée|Éclairage éteint|Connexion…|Synchronisation…|Touche système|Disposition|Restaurer les touches des deux niveaux ?
    Atajo|Acción|Mantén la aplicación abierta.|No se aplicaron los cambios.|Atajos no disponibles|Teclado conectado|Colores aplicados|Perfil restaurado|Efectos integrados activos|Teclas cargadas|Asignación verificada|Luz apagada|Conectando…|Sincronizando…|Tecla del sistema|Distribución|¿Restaurar las teclas de ambas capas?
    Pikanäppäin|Toiminto|Pidä sovellus käynnissä tätä tehostetta varten.|Muutoksia ei otettu käyttöön.|Pikanäppäimet eivät ole käytettävissä|Näppäimistö yhdistetty|Värit käytössä|Yhteys ja profiili palautettu|Sisäiset tehosteet käytössä|Näppäinasettelu ladattu|Määritys tallennettu ja tarkistettu|Valaistus pois|Yhdistetään…|Synkronoidaan…|Järjestelmänäppäin|Asettelu|Palautetaanko molempien tasojen tallennetut näppäimet?
    Scorciatoia|Azione|Lascia aperta l’app per questo effetto.|Modifiche non applicate.|Scorciatoie non disponibili|Tastiera connessa|Colori applicati|Riconnessa, profilo ripristinato|Effetti integrati attivi|Mappatura caricata|Assegnazione salvata e verificata|Illuminazione spenta|Connessione…|Sincronizzazione…|Tasto di sistema|Layout|Ripristinare i tasti salvati per entrambi i livelli?
    """)
    group("""
    Меню|Правый|Пуск / пауза|Стоп|Следующий трек|Предыдущий трек|Перемотка вперёд|Перемотка назад|Без звука|Медиаплеер|Извлечь|Выключение|Сон|Пробуждение|Яркость экрана|Калькулятор|Почта|Этот компьютер|Панель управления|Ассистент|Вырезать|Копировать|Вставить|Найти|Справка|Поиск|Домой|Назад|Вперёд|Избранное|Курсор|Кнопка|Колесо
    Menu|Right|Play / pause|Stop|Next track|Previous track|Fast forward|Rewind|Mute|Media player|Eject|Power off|Sleep|Wake|Screen brightness|Calculator|Mail|This PC|Control panel|Assistant|Cut|Copy|Paste|Find|Help|Search|Home|Back|Forward|Favorites|Pointer|Button|Wheel
    Menu|Prawy|Graj / pauza|Stop|Następny utwór|Poprzedni utwór|Przewiń w przód|Przewiń w tył|Wycisz|Odtwarzacz|Wysuń|Wyłącz|Uśpij|Obudź|Jasność ekranu|Kalkulator|Poczta|Ten komputer|Panel sterowania|Asystent|Wytnij|Kopiuj|Wklej|Znajdź|Pomoc|Szukaj|Start|Wstecz|Dalej|Ulubione|Kursor|Przycisk|Kółko
    Menü|Rechts|Start / Pause|Stopp|Nächster Titel|Voriger Titel|Vorspulen|Zurückspulen|Stumm|Player|Auswerfen|Ausschalten|Ruhezustand|Wecken|Bildhelligkeit|Rechner|E-Mail|Dieser PC|Systemsteuerung|Assistent|Ausschneiden|Kopieren|Einfügen|Finden|Hilfe|Suche|Startseite|Zurück|Vorwärts|Favoriten|Zeiger|Taste|Mausrad
    Menu|Droit|Lecture / pause|Arrêt|Piste suivante|Piste précédente|Avance rapide|Retour rapide|Muet|Lecteur|Éjecter|Éteindre|Veille|Réveil|Luminosité écran|Calculatrice|Courrier|Ce PC|Panneau de configuration|Assistant|Couper|Copier|Coller|Trouver|Aide|Recherche|Accueil|Retour|Suivant|Favoris|Curseur|Bouton|Molette
    Menú|Derecho|Reproducir / pausa|Parar|Siguiente pista|Pista anterior|Avanzar|Rebobinar|Silenciar|Reproductor|Expulsar|Apagar|Suspender|Activar|Brillo de pantalla|Calculadora|Correo|Este equipo|Panel de control|Asistente|Cortar|Copiar|Pegar|Buscar|Ayuda|Búsqueda|Inicio|Atrás|Adelante|Favoritos|Cursor|Botón|Rueda
    Valikko|Oikea|Toista / tauko|Pysäytä|Seuraava kappale|Edellinen kappale|Kelaa eteen|Kelaa taakse|Mykistä|Mediasoitin|Poista levy|Sammuta|Lepotila|Herätä|Näytön kirkkaus|Laskin|Sähköposti|Tämä tietokone|Ohjauspaneeli|Avustaja|Leikkaa|Kopioi|Liitä|Etsi|Ohje|Haku|Aloitussivu|Takaisin|Eteenpäin|Suosikit|Osoitin|Painike|Rulla
    Menu|Destro|Riproduci / pausa|Ferma|Brano successivo|Brano precedente|Avanti veloce|Riavvolgi|Disattiva audio|Lettore multimediale|Espelli|Spegni|Sospendi|Riattiva|Luminosità schermo|Calcolatrice|Posta|Questo PC|Pannello di controllo|Assistente|Taglia|Copia|Incolla|Trova|Guida|Cerca|Pagina iniziale|Indietro|Avanti|Preferiti|Puntatore|Pulsante|Rotella
    """)
    group("""
    Fn (удерживать)|Fn (вкл / выкл)|Fn (одно нажатие)|Прозрачная (как ниже)|Подсветка вкл / выкл|Следующий эффект|Предыдущий эффект|Ускорить|Замедлить|Радиоканал 2,4 ГГц|Смена подключения|Блокировка Win|Частота опроса|Заряд батареи|Отключить клавишу|Системная клавиша|Заменить системную функцию? Она станет недоступна до переназначения или возврата к исходной настройке.
    Fn hold|Fn toggle|Fn once|Transparent|Toggle lighting|Next effect|Previous effect|Faster|Slower|2.4 GHz wireless|Switch connection|Win lock|Polling rate|Battery level|Disable key|System key|Replace the system function? You will lose access until you reassign it or restore its default.
    Fn przytrzymaj|Fn przełącz|Fn raz|Przezroczysty|Przełącz światło|Następny efekt|Poprzedni efekt|Szybciej|Wolniej|Radio 2,4 GHz|Zmień połączenie|Blokada Win|Częstotliwość|Bateria|Wyłącz klawisz|Klawisz systemowy|Zastąpić funkcję systemową? Będzie niedostępna do ponownego przypisania lub przywrócenia.
    Fn halten|Fn umschalten|Fn einmal|Transparent|Licht umschalten|Nächster Effekt|Voriger Effekt|Schneller|Langsamer|2,4 GHz Funk|Verbindung wechseln|Win sperren|Abfragerate|Akkustand|Taste deaktivieren|Systemtaste|Systemfunktion ersetzen? Sie bleibt bis zur Neubelegung oder Wiederherstellung deaktiviert.
    Fn maintenir|Fn basculer|Fn une fois|Transparent|Basculer l’éclairage|Effet suivant|Effet précédent|Accélérer|Ralentir|Radio 2,4 GHz|Changer de connexion|Verrou Win|Fréquence|Batterie|Désactiver|Touche système|Remplacer cette fonction système ? Elle sera indisponible jusqu’à sa réaffectation ou sa restauration.
    Mantener Fn|Alternar Fn|Fn una vez|Transparente|Alternar luz|Efecto siguiente|Efecto anterior|Acelerar|Reducir|Radio 2,4 GHz|Cambiar conexión|Bloquear Win|Frecuencia|Batería|Desactivar tecla|Tecla del sistema|¿Sustituir la función del sistema? No estará disponible hasta que la reasignes o restaures.
    Pidä Fn painettuna|Vaihda Fn-tilaa|Fn kerran|Läpinäkyvä|Vaihda valaistusta|Seuraava tehoste|Edellinen tehoste|Nopeammin|Hitaammin|Langaton 2,4 GHz|Vaihda yhteyttä|Win-lukko|Kyselytaajuus|Akun varaustaso|Poista näppäin käytöstä|Järjestelmänäppäin|Korvataanko järjestelmätoiminto? Se poistuu käytöstä, kunnes määrität sen uudelleen tai palautat oletuksen.
    Tieni premuto Fn|Commuta Fn|Fn una volta|Trasparente|Attiva/disattiva luci|Effetto successivo|Effetto precedente|Più veloce|Più lento|Wireless 2,4 GHz|Cambia connessione|Blocco Win|Frequenza di polling|Livello batteria|Disattiva tasto|Tasto di sistema|Sostituire la funzione di sistema? Sarà inutilizzabile finché non la riassegni o ripristini il valore predefinito.
    """)

    for key in ("Курсор", "Колесо", "Кнопка", "Скорость", "Яркость", "Яркость экрана", "Оттенок", "Насыщенность", "Правый"):
        for suffix in "↑ ↓ ← → 1 2 3 4 5 + − Ctrl Alt Shift Win".split():
            TABLE[key + " " + suffix] = TABLE[key] + " " + suffix
    group("""
    Сохранить профиль|Название профиля|Импорт из JSON…|Экспорт в JSON…|Удалить профиль|Импорт профиля|Экспорт профиля|Заменить|Удалить|Как задумано|Закат|Океан|Неон|Лава|Лес|Синтвейв|Лёд|Конфеты|Светофор|Полиция|Лагуна|Сакура|Аркада|Спектр|Тишина|Жду нажатия… (Esc дважды — отмена)|Добавить цвет (до 6)
    Save profile|Profile name|Import JSON…|Export JSON…|Delete profile|Import profile|Export profile|Replace|Delete|Default palette|Sunset|Ocean|Neon|Lava|Forest|Synthwave|Ice|Candy|Traffic light|Police|Lagoon|Sakura|Arcade|Spectrum|Silence|Press a key · Esc twice to cancel|Add color (up to 6)
    Zapisz profil|Nazwa profilu|Importuj JSON…|Eksportuj JSON…|Usuń profil|Import profilu|Eksport profilu|Zastąp|Usuń|Domyślna paleta|Zachód|Ocean|Neon|Lawa|Las|Synthwave|Lód|Cukierki|Sygnalizacja|Policja|Laguna|Sakura|Arkada|Widmo|Cisza|Naciśnij · 2× Esc anuluj|Dodaj kolor (do 6)
    Profil speichern|Profilname|JSON importieren…|JSON exportieren…|Profil löschen|Profil importieren|Profil exportieren|Ersetzen|Löschen|Standardpalette|Abendrot|Ozean|Neon|Lava|Wald|Synthwave|Eis|Bonbons|Ampel|Polizei|Lagune|Sakura|Arcade|Spektrum|Stille|Taste drücken · 2× Esc|Farbe hinzufügen (bis 6)
    Enregistrer le profil|Nom du profil|Importer JSON…|Exporter JSON…|Supprimer le profil|Importer un profil|Exporter un profil|Remplacer|Supprimer|Palette initiale|Crépuscule|Océan|Néon|Lave|Forêt|Synthwave|Glace|Bonbons|Feu tricolore|Police|Lagon|Sakura|Arcade|Spectre|Silence|Touche · 2× Échap pour annuler|Ajouter une couleur (6 max.)
    Guardar perfil|Nombre del perfil|Importar JSON…|Exportar JSON…|Eliminar perfil|Importar perfil|Exportar perfil|Reemplazar|Eliminar|Paleta original|Atardecer|Océano|Neón|Lava|Bosque|Synthwave|Hielo|Dulces|Semáforo|Policía|Laguna|Sakura|Arcade|Espectro|Silencio|Pulsa · 2× Esc para cancelar|Añadir color (máx. 6)
    Tallenna profiili|Profiilin nimi|Tuo JSON…|Vie JSON…|Poista profiili|Tuo profiili|Vie profiili|Korvaa|Poista|Oletuspaletti|Auringonlasku|Valtameri|Neon|Laava|Metsä|Synthwave|Jää|Karkki|Liikennevalo|Poliisi|Laguuni|Kirsikankukka|Pelihalli|Spektri|Hiljaisuus|Paina näppäintä · Peruuta painamalla Esc kahdesti|Lisää väri (enintään 6)
    Salva profilo|Nome profilo|Importa JSON…|Esporta JSON…|Elimina profilo|Importa profilo|Esporta profilo|Sostituisci|Elimina|Tavolozza predefinita|Tramonto|Oceano|Neon|Lava|Foresta|Synthwave|Ghiaccio|Caramelle|Semaforo|Polizia|Laguna|Ciliegio|Arcade|Spettro|Silenzio|Premi un tasto · Esc due volte per annullare|Aggiungi colore (max 6)
    """)
    group("""
    Конфигурации|Импорт|Экспорт|Основной слой и Fn|Профили для сочетаний перенеси отдельно через «Раскраску».|Проверь сочетания и нажми «Сохранить сочетания»|Файл сохранён|Нет изменений|Изменения клавиш|Проверь назначения. Системные клавиши отмечены ⚠. Не отключай клавиатуру.|Записать в клавиатуру|Недоступное действие или профиль|Выбери другую папку и файл JSON
    Configurations|Import|Export|Base layer and Fn|Transfer linked profiles separately under Colors.|Review and click Save shortcuts|File saved|No changes|Key changes|Check mappings. ⚠ marks system keys. Keep the keyboard connected.|Write to keyboard|Action or profile unavailable|Choose a different folder and a JSON file
    Konfiguracje|Importuj|Eksportuj|Warstwa podstawowa i Fn|Profile skrótów przenieś osobno w zakładce Kolory.|Sprawdź i kliknij Zapisz skróty|Zapisano plik|Brak zmian|Zmiany klawiszy|Sprawdź przypisania. ⚠ oznacza klawisze systemowe. Nie odłączaj klawiatury.|Zapisz w klawiaturze|Brak akcji lub profilu|Wybierz inny folder i plik JSON
    Konfigurationen|Importieren|Exportieren|Basisebene und Fn|Verknüpfte Profile separat unter Farben übertragen.|Prüfen und Kürzel speichern wählen|Datei gespeichert|Keine Änderungen|Tastenänderungen|Belegung prüfen. ⚠ markiert Systemtasten. Tastatur angeschlossen lassen.|Auf Tastatur speichern|Aktion oder Profil fehlt|Anderen Ordner und JSON-Datei wählen
    Configurations|Importer|Exporter|Couche de base et Fn|Transférez les profils séparément dans Couleurs.|Vérifiez puis cliquez sur Enregistrer|Fichier enregistré|Aucun changement|Touches modifiées|Vérifiez les affectations. ⚠ indique les touches système. Ne débranchez pas le clavier.|Écrire sur le clavier|Action ou profil indisponible|Choisissez un autre dossier et un fichier JSON
    Configuraciones|Importar|Exportar|Capa base y Fn|Transfiere los perfiles por separado en Colores.|Revisa los atajos y pulsa Guardar atajos|Archivo guardado|Sin cambios|Teclas modificadas|Revisa las asignaciones. ⚠ indica teclas del sistema. No desconectes el teclado.|Guardar en el teclado|Acción o perfil no disponible|Elige otra carpeta y un archivo JSON
    Määritykset|Tuo|Vie|Perustaso ja Fn|Siirrä liitetyt profiilit erikseen Värit-välilehdellä.|Tarkista ja valitse Tallenna pikanäppäimet|Tiedosto tallennettu|Ei muutoksia|Näppäinmuutokset|Tarkista määritykset. ⚠ merkitsee järjestelmänäppäimiä. Älä irrota näppäimistöä.|Kirjoita näppäimistöön|Toiminto tai profiili ei ole käytettävissä|Valitse toinen kansio ja JSON-tiedosto
    Configurazioni|Importa|Esporta|Livello base e Fn|Trasferisci i profili collegati separatamente in Colori.|Controlla e premi Salva scorciatoie|File salvato|Nessuna modifica|Modifiche ai tasti|Verifica le assegnazioni. ⚠ indica i tasti di sistema. Non scollegare la tastiera.|Scrivi sulla tastiera|Azione o profilo non disponibile|Scegli un’altra cartella e un file JSON
    """)


    group("""
    Гирлянда|Гиперпрыжок|Витраж|Чернила в воде|Маятники|Светлячки|Обжора|Притяжение|Цветомузыка|Чёрная дыра|Калейдоскоп|Снегопад
    String lights|Hyperjump|Stained glass|Ink in water|Pendulums|Fireflies|Muncher|Gravity|Light show|Black hole|Kaleidoscope|Snowfall
    Lampki|Skok w nadprzestrzeń|Witraż|Atrament w wodzie|Wahadła|Świetliki|Łasuch|Przyciąganie|Kolorofon|Czarna dziura|Kalejdoskop|Śnieżyca
    Lichterkette|Hypersprung|Buntglas|Tinte im Wasser|Pendel|Glühwürmchen|Vielfraß|Anziehung|Lichtorgel|Schwarzes Loch|Kaleidoskop|Schneefall
    Guirlande|Hyperespace|Vitrail|Encre dans l’eau|Pendules|Lucioles|Glouton|Attraction|Jeu de lumière|Trou noir|Kaléidoscope|Chute de neige
    Guirnalda|Hipersalto|Vidriera|Tinta en el agua|Péndulos|Luciérnagas|Comilón|Atracción|Luces musicales|Agujero negro|Caleidoscopio|Nevada
    Valoketju|Hyperhyppy|Lasimaalaus|Mustetta vedessä|Heilurit|Tulikärpäset|Ahmatti|Vetovoima|Valoshow|Musta aukko|Kaleidoskooppi|Lumisade
    Luci di festa|Iperspazio|Vetrata|Inchiostro nell’acqua|Pendoli|Lucciole|Mangione|Attrazione|Luci a tempo|Buco nero|Caleidoscopio|Nevicata
    """)
    group("""
    Шаг лампочек|Бегущие огни|Переливы|Через одну|По цветам|Окна|Машины|Стёкла|Контур|Размер капель|Разбег|Призраки|Яркость точек|Время притяжения|Размер вспышек|Размер дыры|Вещество|Лучи|Вращение|Сугробы|Ветер
    Bulb spacing|Chase|Shimmer|Alternating|By color|Windows|Cars|Panes|Outline|Drop size|Spread|Ghosts|Dot brightness|Pull time|Flash size|Hole size|Matter|Rays|Rotation|Snowdrifts|Wind
    Odstęp lampek|Biegnące światła|Migotanie|Na przemian|Kolorami|Okna|Samochody|Szybki|Kontur|Rozmiar kropli|Rozrzut|Duchy|Jasność kropek|Czas przyciągania|Rozmiar błysków|Rozmiar dziury|Materia|Promienie|Obrót|Zaspy|Wiatr
    Lampenabstand|Lauflicht|Schimmern|Abwechselnd|Nach Farben|Fenster|Autos|Scheiben|Kontur|Tropfengröße|Streuung|Geister|Punkthelligkeit|Anziehungsdauer|Blitzgröße|Lochgröße|Materie|Strahlen|Drehung|Schneewehen|Wind
    Écart des ampoules|Chenillard|Scintillement|Une sur deux|Par couleur|Fenêtres|Voitures|Verres|Contour|Taille des gouttes|Écart|Fantômes|Luminosité des points|Durée d’attraction|Taille des éclats|Taille du trou|Matière|Rayons|Rotation|Congères|Vent
    Separación de luces|Luces en marcha|Centelleo|Alternas|Por colores|Ventanas|Coches|Cristales|Contorno|Tamaño de las gotas|Dispersión|Fantasmas|Brillo de los puntos|Tiempo de atracción|Tamaño de los destellos|Tamaño del agujero|Materia|Rayos|Rotación|Montones de nieve|Viento
    Lamppujen väli|Juoksevat valot|Välke|Joka toinen|Väreittäin|Ikkunat|Autot|Lasit|Ääriviiva|Pisaroiden koko|Hajonta|Haamut|Pisteiden kirkkaus|Vetoaika|Välähdysten koko|Aukon koko|Aine|Säteet|Pyöriminen|Kinokset|Tuuli
    Distanza tra le luci|Luci in corsa|Scintillio|Alternate|Per colore|Finestre|Auto|Vetri|Contorno|Dimensione gocce|Divario|Fantasmi|Luminosità punti|Durata attrazione|Dimensione lampi|Dimensione buco|Materia|Raggi|Rotazione|Cumuli di neve|Vento
    """)
    # The keys are stable effect IDs, independent of how the list is sorted.
    group("""
    garland|city|hyperjump|stained_glass|ink|pendulums|fireflies|muncher|gravity|lightshow|black_hole|kaleidoscope|snowfall
    Holiday bulbs run, shimmer or blink in turns.|Keys light up like windows while cars drive along the bottom row.|Stars fly out of the center and stretch into streaks.|Colored panes drift slowly and change shape.|Drops of color spread, swirl and blend.|Columns swing at different speeds, falling in and out of step.|Warm lights float in the dark and sometimes blink together.|The muncher eats dots row by row with ghosts behind. At the end he chases them.|Lights gather around the pressed key and circle it.|Flashes to the music: bass, mids and highs in their own colors.|Light swirls around the dark center and falls in.|Symmetrical patterns of your colors form and dissolve.|Flakes swirl down while snowdrifts grow and slowly melt.
    Świąteczne lampki biegną, migoczą lub mrugają na przemian.|Klawisze świecą jak okna, a dolnym rzędem jadą samochody.|Gwiazdy lecą ze środka i rozciągają się w smugi.|Kolorowe szybki powoli płyną i zmieniają kształt.|Krople koloru rozpływają się, wirują i mieszają.|Kolumny kołyszą się w różnym tempie: układają się we wzór i rozsypują.|Ciepłe światełka krążą w ciemności i czasem mrugają razem.|Łasuch zjada kropki rząd po rzędzie, a gonią go duchy. Na końcu to on goni je.|Światełka zlatują się do naciśniętego klawisza i krążą wokół niego.|Błyski do muzyki: bas, środek i góra we własnych kolorach.|Światło wiruje wokół ciemnego środka i do niego wpada.|Symetryczne wzory z twoich kolorów układają się i rozsypują.|Płatki wirują, a zaspy rosną i powoli topnieją.
    Festliche Lämpchen laufen, schimmern oder blinken abwechselnd.|Tasten leuchten wie Fenster, in der untersten Reihe fahren Autos.|Sterne fliegen aus der Mitte und ziehen sich zu Streifen.|Bunte Scheiben gleiten langsam und ändern ihre Form.|Farbtropfen zerfließen, wirbeln und mischen sich.|Spalten schwingen verschieden schnell, mal im Muster, mal durcheinander.|Warme Lichter schweben im Dunkeln und blinken manchmal gemeinsam.|Der Vielfraß frisst Punkte Reihe für Reihe, Geister jagen ihn. Am Ende jagt er sie.|Lichter sammeln sich um die gedrückte Taste und umkreisen sie.|Blitze zur Musik: Bässe, Mitten und Höhen in eigenen Farben.|Licht wirbelt um die dunkle Mitte und stürzt hinein.|Symmetrische Muster aus deinen Farben entstehen und zerfallen.|Flocken wirbeln herab, Schneewehen wachsen und schmelzen langsam.
    Des ampoules de fête défilent, scintillent ou clignotent en alternance.|Les touches s’allument comme des fenêtres, des voitures roulent sur la rangée du bas.|Les étoiles jaillissent du centre et s’étirent en traits.|Des verres colorés glissent lentement et changent de forme.|Des gouttes de couleur s’étalent, tournoient et se mélangent.|Les colonnes oscillent à des vitesses différentes, en motif puis en désordre.|Des lueurs chaudes flottent dans le noir et clignotent parfois ensemble.|Le glouton mange les points rangée par rangée, poursuivi par des fantômes. À la fin, il les poursuit.|Les lumières se rassemblent autour de la touche pressée et tournent autour d’elle.|Éclats au rythme de la musique : basses, médiums et aigus ont chacun leur couleur.|La lumière tourbillonne autour du centre sombre et y tombe.|Des motifs symétriques de vos couleurs se forment et se défont.|Les flocons tourbillonnent, les congères montent puis fondent doucement.
    Las bombillas festivas corren, centellean o parpadean alternadas.|Las teclas se encienden como ventanas y por la fila inferior pasan coches.|Las estrellas salen del centro y se estiran en líneas.|Cristales de colores se mueven despacio y cambian de forma.|Gotas de color se extienden, giran y se mezclan.|Las columnas oscilan a distinta velocidad: forman un dibujo y se deshacen.|Luces cálidas flotan en la oscuridad y a veces parpadean juntas.|El comilón come puntos fila a fila perseguido por fantasmas. Al final los persigue él.|Las luces acuden a la tecla pulsada y giran a su alrededor.|Destellos con la música: graves, medios y agudos con su propio color.|La luz gira alrededor del centro oscuro y cae en él.|Dibujos simétricos con tus colores se forman y se deshacen.|Los copos caen girando y los montones de nieve crecen y se derriten poco a poco.
    Juhlavalot juoksevat, välkkyvät tai vilkkuvat vuorotellen.|Näppäimet syttyvät kuin ikkunat, ja alarivillä ajaa autoja.|Tähdet lentävät keskeltä ja venyvät viivoiksi.|Värilliset lasit liukuvat hitaasti ja muuttavat muotoaan.|Väripisarat leviävät, pyörteilevät ja sekoittuvat.|Sarakkeet heiluvat eri tahtiin: välillä kuviona, välillä sekaisin.|Lämpimät valot leijuvat pimeässä ja vilkkuvat joskus yhdessä.|Ahmatti syö pisteitä rivi riviltä haamut kannoillaan. Lopussa se jahtaa niitä.|Valot kerääntyvät painetun näppäimen luo ja kiertävät sitä.|Välähdyksiä musiikin tahtiin: bassolla, keskiäänillä ja diskantilla on omat värinsä.|Valo pyörii pimeän keskustan ympärillä ja putoaa siihen.|Symmetriset kuviot väreistäsi syntyvät ja hajoavat.|Hiutaleet leijailevat, kinokset kasvavat ja sulavat hitaasti.
    Le lucine di festa corrono, scintillano o lampeggiano alternate.|I tasti si accendono come finestre e nella riga in basso passano le auto.|Le stelle volano dal centro e si allungano in scie.|Vetri colorati scorrono lentamente e cambiano forma.|Gocce di colore si espandono, girano e si mescolano.|Le colonne oscillano a velocità diverse: formano un disegno e si scompongono.|Luci calde fluttuano nel buio e a volte lampeggiano insieme.|Il mangione mangia i punti riga per riga, inseguito dai fantasmi. Alla fine è lui a inseguirli.|Le luci si raccolgono intorno al tasto premuto e gli girano attorno.|Lampi a ritmo di musica: bassi, medi e alti con i propri colori.|La luce vortica intorno al centro buio e vi cade dentro.|Motivi simmetrici dei tuoi colori si formano e si dissolvono.|I fiocchi scendono volteggiando, i cumuli crescono e si sciolgono piano.
    """)
    group("""
    gradient|rainbow|breath|aurora|plasma|spiral|radar|scanner|heart|police|strobe|fire|matrix|ripples|stars|confetti|comets|fireworks|lava|snake|life|glitch|splash|trail|cross|heatmap|typing|equalizer|bass|loudness|load|helix|shallows|bounce|split_beam
    Your colors move in bands, waves or circles, or shimmer.|Rainbow bands, rings, swirls or synchronized colors.|Your drawing breathes or pulses like a heartbeat.|Ribbons of light drift across the keys.|Colors swirl and blend like plasma.|Colored arms rotate around the center.|A radar beam lights up targets.|A beam sweeps back and forth, leaving a trail.|A double pulse spreads from the center.|Two colors alternate in double flashes.|Warning! Bright flashes across the whole keyboard.|Flames rise from the space bar.|Bright drops fall in columns with fading tails.|Drops send rings across the keys.|Stars appear and fade in the dark.|Random colors flash and fade.|Comets streak across the keys.|Rockets burst into sparks.|Lava bubbles drift and merge.|The snake grows as it eats.|Conway’s Game of Life lights up the grid.|Blocks of keys flicker and shift color.|A wave spreads from each key you press.|Pressed keys light up and fade.|Light travels along the row and column of each press.|Frequently pressed keys look hotter.|Typing shifts the rainbow and flashes each key white.|Bars show the spectrum of PC audio.|The keyboard changes color to the bass beat.|Volume bars travel from right to left.|F keys show CPU load. Number keys show memory usage.|Two light strands weave together and change color.|Crossing lines shimmer like light on a pool floor.|Lights bounce and illuminate the bottom row.|Two beams shoot left and right from each key you press.
    Kolory tworzą pasy, fale, koła lub migoczą.|Tęcza w pasach, kołach, wirze lub na całej klawiaturze.|Twój wzór oddycha lub pulsuje jak serce.|Pasma zorzy płyną po klawiszach.|Kolory wirują i mieszają się jak plazma.|Kolorowe ramiona wirują wokół środka.|Promień radaru podświetla cele.|Smuga światła biegnie tam i z powrotem.|Podwójny impuls rozchodzi się od środka.|Podwójne błyski w dwóch kolorach.|Uwaga! Jasne błyski na całej klawiaturze.|Płomienie unoszą się od spacji.|Jasne krople spadają kolumnami i zostawiają ślad.|Krople tworzą kręgi na klawiszach.|Gwiazdy zapalają się i gasną.|Losowe kolory rozbłyskują i znikają.|Komety zostawiają świetlne smugi.|Rakiety rozsypują się w iskry.|Krople lawy płyną i łączą się.|Wąż je i rośnie.|Gra w życie Conwaya na klawiszach.|Grupy klawiszy migają i zmieniają kolor.|Od naciśniętego klawisza rozchodzi się fala.|Klawisz rozświetla się i gaśnie.|Światło biegnie wzdłuż wiersza i kolumny.|Częściej używane klawisze mają cieplejszy kolor.|Pisanie przesuwa tęczę i rozświetla klawisze na biało.|Słupki pokazują widmo dźwięku z komputera.|Kolory pulsują w rytm basu.|Poziom dźwięku przesuwa się w lewo.|Klawisze F pokazują obciążenie CPU, cyfry zajętość pamięci.|Dwie smugi przeplatają się i zmieniają kolor.|Refleksy światła jak na dnie basenu.|Światła odbijają się od dolnego rzędu.|Dwa promienie biegną w obie strony od klawisza.
    Deine Farben bilden Streifen, Wellen, Ringe oder flimmern.|Regenbogen als Streifen, Ringe, Wirbel oder auf allen Tasten.|Dein Muster atmet oder pulsiert wie ein Herz.|Lichtbänder ziehen über die Tasten.|Farben wirbeln und mischen sich wie Plasma.|Farbige Arme drehen sich um die Mitte.|Ein Radarstrahl beleuchtet Ziele.|Ein Lichtstrahl pendelt und hinterlässt eine Spur.|Ein Doppelpuls breitet sich aus der Mitte aus.|Zwei Farben blitzen abwechselnd doppelt auf.|Achtung! Helle Blitze auf der gesamten Tastatur.|Flammen steigen von der Leertaste auf.|Helle Tropfen fallen spaltenweise mit Leuchtspuren.|Tropfen erzeugen Ringe auf den Tasten.|Sterne leuchten auf und verblassen.|Zufällige Farben blitzen auf und verblassen.|Kometen ziehen Leuchtspuren.|Raketen zerfallen in Funken.|Lavatropfen schweben und verschmelzen.|Die Schlange frisst und wächst.|Conways Spiel des Lebens auf den Tasten.|Tastengruppen flackern und wechseln die Farbe.|Jeder Tastendruck löst eine Welle aus.|Gedrückte Tasten leuchten auf und verblassen.|Licht folgt der Zeile und Spalte der Taste.|Häufig gedrückte Tasten wirken wärmer.|Tippen verschiebt den Regenbogen und lässt Tasten weiß aufblitzen.|Balken zeigen das PC-Audiospektrum.|Die Farben pulsieren zum Bass.|Lautstärkebalken wandern nach links.|F-Tasten zeigen CPU-Last, Ziffern die Speicherbelegung.|Zwei Lichtstränge kreuzen sich und wechseln die Farbe.|Lichtreflexe wie am Beckenboden.|Lichter springen auf der untersten Reihe.|Zwei Strahlen laufen von der Taste nach links und rechts.
    Les couleurs forment des bandes, vagues, cercles ou scintillent.|Arc-en-ciel en bandes, cercles, tourbillon ou sur tout le clavier.|Votre motif respire ou bat comme un cœur.|Des rubans lumineux glissent sur les touches.|Les couleurs se mélangent comme du plasma.|Des bras colorés tournent autour du centre.|Un faisceau radar éclaire les cibles.|Un rayon va et vient en laissant une traînée.|Un double battement part du centre.|Deux couleurs alternent par doubles éclats.|Attention ! Éclairs lumineux sur tout le clavier.|Des flammes montent depuis la barre d’espace.|Des gouttes tombent en colonnes avec une traînée.|Des gouttes créent des ondes circulaires.|Les étoiles apparaissent et s’effacent.|Les touches brillent au hasard puis s’éteignent.|Des comètes laissent des traînées lumineuses.|Des fusées éclatent en étincelles.|Des bulles de lave flottent et fusionnent.|Le serpent mange et grandit.|Le jeu de la vie de Conway sur les touches.|Des groupes de touches clignotent et changent de couleur.|Une vague part de chaque touche pressée.|La touche s’allume puis s’éteint doucement.|La lumière suit la rangée et la colonne de la touche.|Les touches fréquentes prennent une couleur plus chaude.|La frappe décale les couleurs et éclaire la touche en blanc.|Les barres affichent le spectre audio du PC.|Les couleurs pulsent au rythme des basses.|Les barres de volume défilent vers la gauche.|Les touches F indiquent la charge du processeur, les chiffres la mémoire utilisée.|Deux fils lumineux se croisent et changent de couleur.|Des reflets comme au fond d’une piscine.|Les lumières rebondissent sur la rangée du bas.|Deux rayons partent de la touche vers la gauche et la droite.
    Tus colores forman bandas, ondas, círculos o destellos.|Arcoíris en bandas, aros, remolino o en todo el teclado.|Tu diseño respira o late como un corazón.|Cintas de luz recorren las teclas.|Los colores se mezclan como plasma.|Brazos de color giran en torno al centro.|Un radar ilumina los objetivos.|Un haz va y viene dejando un rastro.|Un pulso doble se extiende desde el centro.|Dos colores alternan en destellos dobles.|¡Atención! Destellos intensos en todo el teclado.|Las llamas suben desde la barra espaciadora.|Gotas de luz caen en columnas dejando un rastro.|Las gotas crean ondas circulares.|Las estrellas aparecen y se apagan.|Las teclas brillan al azar y se apagan.|Los cometas dejan estelas de luz.|Los cohetes estallan en chispas.|Las burbujas de lava flotan y se unen.|La serpiente come y crece.|El juego de la vida de Conway en las teclas.|Grupos de teclas parpadean y cambian de color.|Cada pulsación genera una onda.|La tecla se ilumina y se apaga lentamente.|La luz recorre la fila y la columna de la tecla.|Las teclas más usadas tienen tonos más cálidos.|Al escribir, el arcoíris avanza y la tecla se ilumina en blanco.|Las barras muestran el espectro de audio del PC.|Los colores laten al ritmo de los graves.|Las barras de volumen avanzan hacia la izquierda.|Las teclas F muestran la carga de CPU y las cifras el uso de memoria.|Dos hilos de luz se cruzan y cambian de color.|Reflejos como en el fondo de una piscina.|Las luces rebotan en la fila inferior.|Dos haces salen de la tecla en direcciones opuestas.
    Värit liikkuvat raitoina, aaltoina tai renkaina tai tuikkivat.|Sateenkaaren värit liikkuvat raitoina, renkaina, pyörteinä tai yhdessä.|Värityksesi hengittää tai sykkii kuin sydän.|Valonauhat lipuvat näppäinten yli.|Värit pyörivät ja sekoittuvat kuin plasma.|Värilliset sakarat kiertävät keskipistettä.|Tutkan säde valaisee kohteita.|Säde liikkuu edestakaisin ja jättää valojäljen.|Kaksoissyke leviää keskeltä.|Kaksi väriä välähtää vuorotellen kahdesti.|Varoitus! Kirkkaita välähdyksiä koko näppäimistöllä.|Liekit nousevat välilyöntinäppäimestä.|Kirkkaat pisarat putoavat sarakkeittain ja jättävät hiipuvan jäljen.|Pisaroista leviää renkaita näppäimille.|Tähdet syttyvät ja sammuvat pimeässä.|Satunnaiset värit välähtävät ja hiipuvat.|Komeetat kiitävät näppäinten yli.|Raketit räjähtävät kipinöiksi.|Laavakuplat liikkuvat ja sulautuvat.|Mato kasvaa syödessään.|Conwayn Elämän peli valaisee ruudukon.|Näppäinryhmät välkkyvät ja vaihtavat väriä.|Jokainen painallus synnyttää aallon.|Painettu näppäin syttyy ja himmenee.|Valo kulkee painetun näppäimen riviä ja saraketta pitkin.|Usein painetut näppäimet hehkuvat kuumempina.|Kirjoitus siirtää sateenkaarta ja väläyttää näppäimen valkoisena.|Palkit näyttävät tietokoneen äänen taajuusjakauman.|Väri vaihtuu basson tahdissa.|Äänitasopalkit kulkevat oikealta vasemmalle.|F-näppäimet näyttävät suorittimen kuorman ja numerot muistin käytön.|Kaksi valonauhaa punoutuu yhteen ja vaihtaa väriä.|Risteävät viivat välkkyvät kuin valo altaan pohjalla.|Valot pomppivat ja valaisevat alarivin.|Painetusta näppäimestä lähtee säde vasemmalle ja oikealle.
    I colori scorrono in bande, onde o cerchi oppure scintillano.|Arcobaleno a bande, anelli, vortici o colori sincronizzati.|Il disegno respira o pulsa come un cuore.|Nastri luminosi scorrono sui tasti.|I colori ruotano e si fondono come plasma.|Bracci colorati ruotano intorno al centro.|Un raggio radar illumina i bersagli.|Un raggio va avanti e indietro lasciando una scia.|Un doppio impulso si propaga dal centro.|Due colori si alternano con doppi lampi.|Attenzione! Lampi intensi su tutta la tastiera.|Le fiamme salgono dalla barra spaziatrice.|Gocce luminose cadono in colonne lasciando scie che svaniscono.|Le gocce generano cerchi sui tasti.|Le stelle appaiono e svaniscono nel buio.|Colori casuali lampeggiano e svaniscono.|Le comete sfrecciano sui tasti.|I razzi esplodono in scintille.|Bolle di lava si muovono e si fondono.|Il serpente cresce mangiando.|Il gioco della vita di Conway illumina la griglia.|Gruppi di tasti tremolano e cambiano colore.|Ogni pressione genera un’onda.|I tasti premuti si illuminano e si spengono lentamente.|La luce percorre la riga e la colonna del tasto premuto.|I tasti più usati assumono colori più caldi.|Digitando si sposta l’arcobaleno e il tasto lampeggia di bianco.|Le barre mostrano lo spettro audio del PC.|La tastiera cambia colore a ritmo dei bassi.|Le barre del volume scorrono da destra a sinistra.|I tasti F mostrano il carico CPU e i numeri l’uso della memoria.|Due fili luminosi si intrecciano e cambiano colore.|Le linee si incrociano come riflessi sul fondo di una piscina.|Le luci rimbalzano illuminando la riga inferiore.|Da ogni tasto premuto partono due raggi verso sinistra e destra.
    """)
    group("""
    Нет ответа от клавиатуры|Подключи только одну Rainy 75|Не удалось передать запрос|Требуется прошивка Rainy Studio|Подключи приёмник или кабель USB|Нет подтверждения применения профиля|Профиль принят. Включи подсветку и увеличь яркость клавиатуры.|Профиль принят, но вывод на светодиоды пока не подтверждён.|Клавиатура отклонила профиль. Повтори отправку.|Нет подтверждения VIA. Обнови данные клавиатуры.|Ошибка передачи VIA|Назначение изменилось. Сначала обнови раскладку.|Эта клавиша защищена от переназначения|Запись не подтвердилась. Обнови раскладку и проверь.|Раскладка восстановлена не полностью. Повтори.|Недопустимый параметр эффекта|Параметры изменились частично. Обнови данные.|Недопустимый цвет|Цвет не подтвердился. Повтори.|Недопустимая яркость|Это действие нельзя назначить|Нужны 81 цвет в формате #RRGGBB
    Keyboard not responding|Connect only one Rainy 75|Request failed|Rainy Studio firmware required|Connect the receiver or USB cable|Profile not confirmed|Profile received. Turn lighting on and raise brightness.|Profile received. LED output not confirmed.|Keyboard rejected the profile. Retry.|No VIA confirmation. Refresh keyboard data.|VIA transfer failed|Mapping changed. Refresh first.|This key is protected|Write not verified. Refresh the layout and check.|Incomplete restore. Refresh and retry.|Invalid effect setting|Partial update. Refresh settings.|Invalid color|Color not verified. Retry.|Invalid brightness|Action not supported|Expected 81 colors in #RRGGBB format
    Klawiatura nie odpowiada|Podłącz tylko jedną Rainy 75|Błąd wysyłania|Wymagany firmware Rainy Studio|Podłącz odbiornik lub kabel USB|Profil niepotwierdzony|Odebrano profil. Włącz światło i zwiększ jasność.|Odebrano profil. Brak potwierdzenia LED.|Profil odrzucony. Spróbuj ponownie.|Brak potwierdzenia VIA. Odśwież dane.|Błąd transmisji VIA|Układ zmieniony. Najpierw odśwież.|Klawisz chroniony|Zapis niepotwierdzony. Sprawdź układ.|Niepełne przywrócenie. Odśwież i ponów.|Błędny parametr efektu|Częściowa zmiana. Odśwież.|Błędny kolor|Kolor niepotwierdzony. Ponów.|Błędna jasność|Niedozwolona akcja|Wymagane 81 kolorów #RRGGBB
    Tastatur antwortet nicht|Nur eine Rainy 75 anschließen|Anfrage fehlgeschlagen|Rainy Studio Firmware erforderlich|Empfänger oder USB-Kabel anschließen|Profil nicht bestätigt|Profil empfangen. Licht einschalten und Helligkeit erhöhen.|Profil empfangen. LED-Ausgabe unbestätigt.|Profil abgelehnt. Erneut senden.|Keine VIA-Bestätigung. Daten aktualisieren.|VIA-Übertragung fehlgeschlagen|Belegung geändert. Erst aktualisieren.|Taste geschützt|Schreiben unbestätigt. Belegung prüfen.|Unvollständig. Aktualisieren und wiederholen.|Ungültige Effekteinstellung|Teilweise geändert. Aktualisieren.|Ungültige Farbe|Farbe unbestätigt. Wiederholen.|Ungültige Helligkeit|Aktion nicht zulässig|81 Farben im Format #RRGGBB erforderlich
    Le clavier ne répond pas|Connectez un seul Rainy 75|Échec de la requête|Micrologiciel Rainy Studio requis|Branchez le récepteur ou le câble USB|Profil non confirmé|Profil reçu. Activez la lumière et augmentez la luminosité.|Profil reçu. Sortie LED non confirmée.|Profil refusé. Réessayez.|Pas de confirmation VIA. Actualisez.|Erreur de transfert VIA|Affectation modifiée. Actualisez.|Touche protégée|Écriture non confirmée. Vérifiez les touches.|Restauration partielle. Actualisez et réessayez.|Réglage d’effet incorrect|Modification partielle. Actualisez.|Couleur invalide|Couleur non confirmée. Réessayez.|Luminosité invalide|Action impossible|81 couleurs au format #RRGGBB requises
    El teclado no responde|Conecta solo un Rainy 75|Error al enviar|Se requiere el firmware Rainy Studio|Conecta el receptor o el cable USB|Perfil sin confirmar|Perfil recibido. Activa la luz y sube el brillo.|Perfil recibido. Salida LED sin confirmar.|Perfil rechazado. Reintenta.|Sin confirmación VIA. Actualiza los datos.|Error de transferencia VIA|Asignación modificada. Actualiza primero.|Tecla protegida|Escritura sin confirmar. Revisa las teclas.|Restauración parcial. Actualiza y reintenta.|Ajuste de efecto no válido|Cambio parcial. Actualiza.|Color no válido|Color sin confirmar. Reintenta.|Brillo no válido|Acción no permitida|Se requieren 81 colores #RRGGBB
    Näppäimistö ei vastaa|Liitä vain yksi Rainy 75|Pyyntö epäonnistui|Rainy Studio -laiteohjelmisto vaaditaan|Liitä vastaanotin tai USB-kaapeli|Profiilia ei vahvistettu|Profiili vastaanotettu. Kytke valaistus ja lisää kirkkautta.|Profiili vastaanotettu. LED-valoja ei vahvistettu.|Näppäimistö hylkäsi profiilin. Yritä uudelleen.|VIA ei vahvistanut. Päivitä näppäimistön tiedot.|VIA-siirto epäonnistui|Määritys muuttui. Päivitä ensin.|Näppäin on suojattu|Kirjoitusta ei vahvistettu. Päivitä ja tarkista asettelu.|Palautus jäi kesken. Päivitä ja yritä uudelleen.|Virheellinen tehosteasetus|Osittainen päivitys. Päivitä asetukset.|Virheellinen väri|Väriä ei vahvistettu. Yritä uudelleen.|Virheellinen kirkkaus|Toimintoa ei tueta|Anna 81 väriä muodossa #RRGGBB
    La tastiera non risponde|Collega una sola Rainy 75|Richiesta non riuscita|Serve il firmware Rainy Studio|Collega il ricevitore o il cavo USB|Profilo non confermato|Profilo ricevuto. Accendi le luci e aumenta la luminosità.|Profilo ricevuto. Uscita LED non confermata.|Profilo rifiutato dalla tastiera. Riprova.|Nessuna conferma VIA. Aggiorna i dati della tastiera.|Trasferimento VIA non riuscito|Assegnazione cambiata. Aggiorna prima di procedere.|Tasto protetto|Scrittura non confermata. Aggiorna e verifica il layout.|Ripristino incompleto. Aggiorna e riprova.|Parametro effetto non valido|Aggiornamento parziale. Aggiorna le impostazioni.|Colore non valido|Colore non confermato. Riprova.|Luminosità non valida|Azione non supportata|Servono 81 colori in formato #RRGGBB
    """)
    group("""
    Invalid layout|Invalid shortcuts|Invalid JSON|Invalid keycode|Ошибка чтения|Ошибка записи|Ошибка сохранения|Автосохранение отключено. Используй экспорт JSON.|Выбери собственное название до 48 символов.|Введи шесть шестнадцатеричных цифр, например #7F9DFF|Выбрано клавиш|Автозапуск включён|Автозапуск выключен|Не удалось изменить автозапуск|Редактор уже запущен. Проверь значок в трее.|Rainy Studio работает в трее|Анимация с ПК продолжает играть. Чтобы выйти совсем, нажми «Выход» в меню значка.|Обнови раскладку|Назначение отменено|Эффект недоступен|Этот профиль удалён
    Invalid layout or model|Invalid shortcuts|Invalid JSON|Invalid keycode|Read error|Write error|Save failed|Autosave disabled. Export JSON.|Use a unique name up to 48 characters.|Enter six hex digits, e.g. #7F9DFF|Selected keys|Startup enabled|Startup disabled|Startup change failed|Already running. Check the tray.|Rainy Studio is in the tray|The effect is still playing. Choose Exit in the tray menu to quit.|Refresh layout|Assignment cancelled|Effect unavailable|Profile deleted
    Błędny układ lub model|Błędne skróty|Błędny JSON|Błędny kod|Błąd odczytu|Błąd zapisu|Zapis nieudany|Autozapis wyłączony. Eksportuj JSON.|Użyj unikalnej nazwy do 48 znaków.|Wpisz sześć cyfr HEX, np. #7F9DFF|Wybrane klawisze|Autostart włączony|Autostart wyłączony|Błąd autostartu|Aplikacja już działa. Sprawdź zasobnik.|Rainy Studio działa w tle|Efekt działa. Aby zakończyć, wybierz Wyjdź w zasobniku.|Odśwież układ|Anulowano|Efekt niedostępny|Profil usunięty
    Ungültige Belegung oder Modell|Ungültige Kürzel|Ungültiges JSON|Ungültiger Tastencode|Lesefehler|Schreibfehler|Speichern fehlgeschlagen|Autospeichern aus. JSON exportieren.|Eigenen Namen mit bis zu 48 Zeichen wählen.|Sechs HEX-Ziffern eingeben, z. B. #7F9DFF|Ausgewählte Tasten|Autostart aktiv|Autostart aus|Autostart nicht geändert|Läuft bereits. Infobereich prüfen.|Rainy Studio läuft im Hintergrund|Der Effekt läuft weiter. Im Infobereich Beenden wählen.|Belegung aktualisieren|Abgebrochen|Effekt nicht verfügbar|Profil gelöscht
    Modèle ou disposition invalide|Raccourcis invalides|JSON invalide|Code de touche invalide|Erreur de lecture|Erreur d’écriture|Échec de sauvegarde|Sauvegarde auto désactivée. Exportez en JSON.|Nom unique de 48 caractères maximum.|Saisissez six chiffres HEX, ex. #7F9DFF|Touches sélectionnées|Démarrage activé|Démarrage désactivé|Démarrage non modifié|Déjà ouvert. Vérifiez la zone de notification.|Rainy Studio en arrière-plan|L’effet continue. Choisissez Quitter dans la zone de notification pour sortir.|Actualisez les touches|Annulé|Effet indisponible|Profil supprimé
    Modelo o distribución no válidos|Atajos no válidos|JSON no válido|Código de tecla no válido|Error de lectura|Error de escritura|Error al guardar|Autoguardado desactivado. Exporta JSON.|Usa un nombre único de hasta 48 caracteres.|Escribe seis dígitos HEX, p. ej. #7F9DFF|Teclas seleccionadas|Inicio activo|Inicio desactivado|Error al cambiar el inicio|Ya se está ejecutando. Revisa la bandeja.|Rainy Studio en segundo plano|El efecto sigue activo. Elige Salir en la bandeja para cerrar.|Actualiza las teclas|Cancelado|Efecto no disponible|Perfil eliminado
    Virheellinen asettelu tai malli|Virheelliset pikanäppäimet|Virheellinen JSON|Virheellinen näppäinkoodi|Lukuvirhe|Kirjoitusvirhe|Tallennus epäonnistui|Automaattitallennus pois. Vie JSON-tiedosto.|Anna yksilöllinen nimi, enintään 48 merkkiä.|Anna kuusi heksanumeroa, esim. #7F9DFF|Valitut näppäimet|Automaattikäynnistys käytössä|Automaattikäynnistys pois|Käynnistysasetuksen muutos epäonnistui|Jo käynnissä. Tarkista ilmoitusalue.|Rainy Studio on ilmoitusalueella|Tehoste jatkuu. Valitse ilmoitusalueen valikosta Lopeta.|Päivitä asettelu|Määritys peruttu|Tehoste ei ole käytettävissä|Profiili poistettu
    Layout o modello non valido|Scorciatoie non valide|JSON non valido|Codice tasto non valido|Errore di lettura|Errore di scrittura|Salvataggio non riuscito|Salvataggio automatico disattivato. Esporta in JSON.|Usa un nome univoco di massimo 48 caratteri.|Inserisci sei cifre esadecimali, ad es. #7F9DFF|Tasti selezionati|Avvio automatico attivo|Avvio automatico disattivato|Modifica dell’avvio non riuscita|App già aperta. Controlla l’area di notifica.|Rainy Studio è nell’area di notifica|L’effetto continua. Scegli Esci dal menu nell’area di notifica per chiudere.|Aggiorna layout|Assegnazione annullata|Effetto non disponibile|Profilo eliminato
    """)
    if not LANG:
        TABLE.update({"Invalid layout": "Неверная раскладка или модель", "Invalid shortcuts": "Неверные сочетания",
                      "Invalid JSON": "Некорректный JSON", "Invalid keycode": "Неверный код клавиши"})
    group("""
    Импорт, экспорт и удаление|Предыдущие профили|Следующие профили|Скопировать HEX|Ввести точные значения RGB|Изменения сохраняются на этом ПК|Начальный цвет|Конечный цвет|Выделить|Яркость профиля|Цвет клавиш|Изменения в редакторе|Передаю профиль…|Включаю штатные эффекты…|Запуск эффекта с ПК…|Чтение раскладки…|Яркость клавиатуры|Раскладка восстановлена|В редакторе есть новые изменения|Свой профиль|Цвет эффекта записан в клавиатуру|Пользовательская раскраска активна|Мята|Белый|Нет звука|Нажми клавишу, которую должна выдавать выбранная|Реагирует во всех программах.|По USB кадры передаются чаще, чем через донгл.|Нажми, чтобы изменить. Перетащи, чтобы поменять местами. Правая кнопка — убрать|защищена|системная|Мой профиль
    Import, export and delete|Previous profiles|Next profiles|Copy HEX|Enter RGB values|Changes are stored on this PC|Start color|End color|Select|Profile brightness|Key color|Editor changes|Sending profile…|Enabling built-in effects…|Starting PC effect…|Reading layout…|Keyboard brightness|Layout restored|New edits pending|Custom profile|Effect color saved|Custom colors active|Mint|White|No audio|Press the key to assign|Works across all apps.|USB delivers frames faster than the receiver.|Click to edit. Drag to reorder. Right-click to remove|protected|system|My profile
    Import, eksport i usuwanie|Poprzednie profile|Następne profile|Kopiuj HEX|Wpisz RGB|Zmiany są zapisane lokalnie|Kolor początkowy|Kolor końcowy|Zaznacz|Jasność profilu|Kolor klawiszy|Zmiany w edytorze|Wysyłanie profilu…|Włączanie efektów…|Uruchamianie efektu…|Odczyt układu…|Jasność klawiatury|Przywrócono układ|Nowe zmiany|Własny profil|Zapisano kolor|Własne kolory aktywne|Mięta|Biały|Brak dźwięku|Naciśnij przypisywany klawisz|Działa we wszystkich aplikacjach.|USB przesyła klatki szybciej niż odbiornik.|Kliknij, aby zmienić. Przeciągnij, aby zmienić kolejność. Prawy przycisk usuwa|chroniony|systemowy|Mój profil
    Import, Export und Löschen|Vorige Profile|Nächste Profile|HEX kopieren|RGB eingeben|Änderungen werden lokal gespeichert|Startfarbe|Endfarbe|Auswählen|Profilhelligkeit|Tastenfarbe|Änderungen|Profil senden…|Geräteeffekte aktivieren…|PC-Effekt starten…|Belegung lesen…|Tastaturhelligkeit|Belegung wiederhergestellt|Neue Änderungen|Eigenes Profil|Farbe gespeichert|Eigene Farben aktiv|Minze|Weiß|Kein Ton|Gewünschte Taste drücken|Funktioniert in allen Apps.|USB überträgt mehr Bilder als der Empfänger.|Klick zum Ändern. Ziehen, um die Reihenfolge zu ändern. Rechtsklick zum Entfernen|geschützt|System|Mein Profil
    Importer, exporter et supprimer|Profils précédents|Profils suivants|Copier HEX|Saisir les valeurs RGB|Modifications enregistrées sur ce PC|Couleur initiale|Couleur finale|Sélectionner|Luminosité du profil|Couleur des touches|Modifications|Envoi du profil…|Activation des effets…|Lancement de l’effet…|Lecture des touches…|Luminosité du clavier|Touches restaurées|Nouvelles modifications|Profil personnel|Couleur enregistrée|Couleurs personnalisées|Menthe|Blanc|Pas de son|Appuyez sur la touche à affecter|Actif dans toutes les applications.|L’USB transmet plus d’images que le récepteur.|Cliquez pour modifier. Glissez pour changer l’ordre. Clic droit pour retirer|protégée|système|Mon profil
    Importar, exportar y eliminar|Perfiles anteriores|Perfiles siguientes|Copiar HEX|Introducir RGB|Cambios guardados en este equipo|Color inicial|Color final|Seleccionar|Brillo del perfil|Color de teclas|Cambios|Enviando perfil…|Activando efectos…|Iniciando efecto…|Leyendo teclas…|Brillo del teclado|Teclas restauradas|Cambios pendientes|Perfil propio|Color guardado|Colores propios activos|Menta|Blanco|Sin audio|Pulsa la tecla que quieres asignar|Funciona en todas las aplicaciones.|El USB transmite más imágenes que el receptor.|Clic para editar. Arrastra para cambiar el orden. Clic derecho para quitar|protegida|sistema|Mi perfil
    Tuo, vie ja poista|Edelliset profiilit|Seuraavat profiilit|Kopioi HEX|Syötä RGB-arvot|Muutokset tallennetaan tälle tietokoneelle|Alkuväri|Loppuväri|Valitse|Profiilin kirkkaus|Näppäimen väri|Muokkaimen muutokset|Lähetetään profiilia…|Otetaan sisäiset tehosteet käyttöön…|Käynnistetään PC-tehostetta…|Luetaan asettelua…|Näppäimistön kirkkaus|Asettelu palautettu|Uusia muutoksia odottaa|Oma profiili|Tehosteen väri tallennettu|Omat värit käytössä|Minttu|Valkoinen|Ei ääntä|Paina määritettävää näppäintä|Toimii kaikissa sovelluksissa.|USB siirtää kuvia nopeammin kuin vastaanotin.|Muokkaa napsauttamalla. Vaihda järjestystä vetämällä. Poista hiiren oikealla painikkeella|suojattu|järjestelmä|Oma profiili
    Importa, esporta ed elimina|Profili precedenti|Profili successivi|Copia HEX|Inserisci valori RGB|Modifiche salvate su questo PC|Colore iniziale|Colore finale|Seleziona|Luminosità profilo|Colore tasto|Modifiche nell’editor|Invio profilo…|Attivazione effetti integrati…|Avvio effetto PC…|Lettura layout…|Luminosità tastiera|Layout ripristinato|Nuove modifiche in sospeso|Profilo personalizzato|Colore effetto salvato|Colori personalizzati attivi|Menta|Bianco|Audio assente|Premi il tasto da assegnare|Funziona in tutte le app.|USB trasmette più fotogrammi del ricevitore.|Clic per modificare. Trascina per cambiare l’ordine. Clic destro per rimuovere|protetto|di sistema|Il mio profilo
    """)
    group("""
    Сменить оттенок|Сброс|Задержка опроса|Версия VIA|Спецфункция L|Замок|ОС|Заряд|Связь|Опрос|Слой 0|Проверяю подключение…|Неизвестная операция|Цвет эффекта|Гц|Свернуть в трей
    Cycle hue|Reset|Polling delay|VIA version|Special L|Lock|OS|Battery|Link|Polling|Layer 0|Connecting…|Unknown operation|Effect color|Hz|Minimize to tray
    Zmień odcień|Reset|Opóźnienie|Wersja VIA|Specjalne L|Blokada|OS|Bateria|Łącze|Odczyt|Warstwa 0|Łączenie…|Nieznana operacja|Kolor efektu|Hz|Zwiń do zasobnika
    Farbton wechseln|Reset|Abfrageverzug|VIA-Version|Sonderfunktion L|Sperre|OS|Akku|Link|Rate|Ebene 0|Verbinden…|Unbekannter Vorgang|Effektfarbe|Hz|In den Infobereich
    Changer la teinte|Reset|Délai|Version VIA|Spécial L|Verrou|OS|Charge|Lien|Taux|Niveau 0|Connexion…|Opération inconnue|Couleur de l’effet|Hz|Réduire en arrière-plan
    Cambiar tono|Reiniciar|Retardo|Versión VIA|Especial L|Bloqueo|SO|Carga|Enlace|Tasa|Capa 0|Conectando…|Operación desconocida|Color del efecto|Hz|Minimizar a la bandeja
    Kierrätä sävyä|Nollaa|Kyselyviive|VIA-versio|Erikoisnäppäin L|Lukitus|Käyttöjärjestelmä|Akku|Yhteys|Kysely|Taso 0|Yhdistetään…|Tuntematon toiminto|Tehosteen väri|Hz|Pienennä ilmoitusalueelle
    Scorri tonalità|Ripristina|Ritardo polling|Versione VIA|Speciale L|Blocco|Sistema operativo|Batteria|Connessione|Polling|Livello 0|Connessione…|Operazione sconosciuta|Colore effetto|Hz|Riduci nell’area di notifica
    """)

    if LANG:
        for source, target in {
            "Редактор доступен без подключения": "○  Нет связи", "Нет связи с клавиатурой · превью идёт с неё": "Нет ответа от клавиатуры",
            "Нет ответа. Разбуди клавиатуру и повтори попытку.": "Нет ответа от клавиатуры",
            "Нет ответа о выводе": "Нет ответа от клавиатуры", "Нет подтверждения возврата к эффектам": "Нет подтверждения VIA. Обнови данные клавиатуры.",
            "Для отправки нужна прошивка Rainy Studio": "Требуется прошивка Rainy Studio",
            "Нужна прошивка Rainy Studio": "Требуется прошивка Rainy Studio",
            "Выдели рамкой или удерживай Ctrl для отдельных клавиш. Esc снимает выделение.": "Выдели рамкой. Ctrl добавляет и убирает отдельные клавиши. Esc снимает выделение.",
            "Вернуть эффекты клавиатуры": "Штатные эффекты", "Вернуть настройки этого эффекта по умолчанию": "Сбросить",
            "Не удалось прочитать настройки": "Ошибка чтения", "Запустить": "Запустить на клавиатуре",
            "Клавишу Fn переназначить нельзя: без неё пропадёт слой Fn": "Эта клавиша защищена от переназначения",
            "Эту клавишу нельзя назначить": "Это действие нельзя назначить",
            "Экспорт цветов": "Экспорт профиля", "Палитра экспортирована без регулировки яркости": "Файл сохранён",
            "Спец L": "Спецфункция L", "Цвет HEX": "Цвет",
        }.items():
            TABLE[source] = TABLE[target]
        TABLE["2,4 ГГц"] = "2,4 GHz" if LANG in (6, 7) else "2.4 GHz"
        for source, target in (("Эфф −","Предыдущий эффект"), ("Свет +","Яркость +"), ("Свет −","Яркость −"),
                               ("Темп +","Ускорить"), ("Темп −","Замедлить")):
            TABLE[source] = TABLE[target]

    group("""
    Выбрано клавиш|Не удалось изменить автозапуск|Клавиатура Rainy 75 Pro, 81 клавиша|Насыщенность, светлота и цветовой тон|Заводская прошивка · доступен предпросмотр|Подсветка включена|Invalid settings
    Keys selected|Could not change startup settings|Rainy 75 Pro keyboard, 81 keys|Saturation, lightness and hue|Factory firmware · preview only|Lighting enabled|Invalid settings
    Zaznaczono klawiszy|Nie udało się zmienić autostartu|Klawiatura Rainy 75 Pro, 81 klawiszy|Nasycenie, jasność i odcień|Fabryczne oprogramowanie · tylko podgląd|Podświetlenie włączone|Nieprawidłowe ustawienia
    Ausgewählte Tasten|Autostart konnte nicht geändert werden|Tastatur Rainy 75 Pro, 81 Tasten|Sättigung, Helligkeit und Farbton|Werksfirmware · nur Vorschau|Beleuchtung eingeschaltet|Ungültige Einstellungen
    Touches sélectionnées|Modification du démarrage impossible|Clavier Rainy 75 Pro, 81 touches|Saturation, luminosité et teinte|Micrologiciel d’origine · aperçu uniquement|Éclairage activé|Paramètres incorrects
    Teclas seleccionadas|No se pudo cambiar el inicio automático|Teclado Rainy 75 Pro, 81 teclas|Saturación, luminosidad y tono|Firmware de fábrica · solo vista previa|Iluminación activada|Ajustes no válidos
    Valittuja näppäimiä|Käynnistysasetuksia ei voitu muuttaa|Rainy 75 Pro -näppäimistö, 81 näppäintä|Kylläisyys, valoisuus ja sävy|Alkuperäinen laiteohjelmisto · vain esikatselu|Valaistus käytössä|Virheelliset asetukset
    Tasti selezionati|Impossibile modificare l’avvio automatico|Tastiera Rainy 75 Pro, 81 tasti|Saturazione, luminosità e tonalità|Firmware originale · solo anteprima|Illuminazione attiva|Impostazioni non valide
    """)
    if not LANG:
        TABLE["Invalid settings"] = "Неверные настройки"

    for label, key in (("Отменить","Ctrl+Z"), ("Повторить","Ctrl+Y"), ("Применить","Ctrl+Enter"),
                       ("Снять выделение","Esc"), ("Сохранить профиль","Ctrl+S")):
        TABLE[label + "   " + key] = tr(label) + "   " + key

    group("""
    Снять выделение|Пока приложение запущено, восстанавливает последний отправленный профиль, если клавиатура его сбросила.|Программа стартует свёрнутой в трей и, если включено «Возвращать после подключения», сама возвращает раскраску после перезагрузки ПК или клавиатуры.|Ошибка USB|Неизвестная прошивка|Повреждён образ прошивки|Не удалось подтвердить CRC|Ошибка записи пакета
    Clear selection|Restore the last profile if the keyboard loses it while the app is running.|Start in the tray. If reconnect restore is on, colors return after the PC or keyboard restarts.|USB error|Unknown firmware|Invalid firmware image|CRC not confirmed|Packet write failed
    Odznacz|Przywróć ostatni profil, jeśli klawiatura go utraci podczas działania aplikacji.|Uruchom w zasobniku. Gdy przywracanie jest włączone, kolory wrócą po restarcie komputera lub klawiatury.|Błąd USB|Nieznane oprogramowanie|Uszkodzony obraz oprogramowania|Nie potwierdzono CRC|Błąd zapisu pakietu
    Auswahl aufheben|Letztes Profil wiederherstellen, falls die Tastatur es bei laufender App verliert.|Im Infobereich starten. Bei aktiver Wiederherstellung werden die Farben nach einem Neustart von PC oder Tastatur erneut angewendet.|USB-Fehler|Unbekannte Firmware|Ungültiges Firmware-Abbild|CRC nicht bestätigt|Paket konnte nicht geschrieben werden
    Désélectionner|Restaurer le dernier profil si le clavier le perd pendant que l’application est ouverte.|Démarrer dans la zone de notification. Si la restauration est activée, les couleurs reviennent après le redémarrage du PC ou du clavier.|Erreur USB|Micrologiciel inconnu|Image du micrologiciel incorrecte|CRC non confirmé|Échec de l’écriture du paquet
    Quitar selección|Recupera el último perfil si el teclado lo pierde con la aplicación abierta.|Inicia en la bandeja. Si se activa la restauración, los colores vuelven al reiniciar el PC o el teclado.|Error de USB|Firmware desconocido|Imagen de firmware dañada|CRC sin confirmar|Error al escribir el paquete
    Poista valinta|Palauta viimeisin profiili, jos näppäimistö kadottaa sen sovelluksen ollessa käynnissä.|Käynnistä ilmoitusalueella. Jos palautus on käytössä, värit palautuvat tietokoneen tai näppäimistön käynnistyessä uudelleen.|USB-virhe|Tuntematon laiteohjelmisto|Viallinen laiteohjelmistotiedosto|CRC:tä ei vahvistettu|Paketin kirjoitus epäonnistui
    Deseleziona tutto|Ripristina l’ultimo profilo se la tastiera lo perde mentre l’app è aperta.|Avvia nell’area di notifica. Se il ripristino è attivo, i colori tornano al riavvio del PC o della tastiera.|Errore USB|Firmware sconosciuto|Immagine firmware non valida|CRC non confermato|Scrittura pacchetto non riuscita
    """)
    TABLE["Снять выделение   Esc"] = tr("Снять выделение") + "   Esc"

    group('''
    Не запускать|Открывать главное окно|Запускать в трее
    Disabled|Show the main window|Start in the system tray
    Wyłączone|Otwórz okno główne|Uruchom w zasobniku
    Deaktiviert|Hauptfenster öffnen|Im Infobereich starten
    Désactivé|Afficher la fenêtre principale|Démarrer dans la zone de notification
    Desactivado|Abrir la ventana principal|Iniciar en la bandeja del sistema
    Ei automaattikäynnistystä|Avaa pääikkuna|Käynnistä ilmoitusalueella
    Disattivato|Mostra finestra principale|Avvia nell’area di notifica
    ''')


    group("""
    Профили приложений|Приложение|Удалить привязку|Экспорт всех настроек|Выбери EXE и профиль. Он включится вместе с приложением.|Заряд батареи · Fn + Space|Низкий заряд|Сохранено без раскладки
    App profiles|Application|Remove link|Export all settings|Choose an EXE and a profile. It turns on with the app.|Battery · Fn + Space|Low battery|Saved without layout
    Profile aplikacji|Aplikacja|Usuń powiązanie|Eksportuj ustawienia|Wybierz EXE i profil. Włączy się razem z aplikacją.|Bateria · Fn + Space|Niski poziom baterii|Zapisano bez układu
    App-Profile|Anwendung|Verknüpfung entfernen|Einstellungen exportieren|EXE und Profil wählen. Es wird mit der Anwendung aktiv.|Akku · Fn + Space|Akku fast leer|Ohne Layout gespeichert
    Profils par application|Application|Supprimer l’association|Exporter les réglages|Choisissez un EXE et un profil. Il s’active avec l’application.|Batterie · Fn + Space|Batterie faible|Enregistré sans disposition
    Perfiles por aplicación|Aplicación|Quitar vínculo|Exportar ajustes|Elige un EXE y un perfil. Se activa con la aplicación.|Batería · Fn + Space|Batería baja|Guardado sin distribución
    Sovellusprofiilit|Sovellus|Poista liitos|Vie kaikki asetukset|Valitse EXE ja profiili. Se tulee käyttöön sovelluksen mukana.|Akku · Fn + Space|Akku vähissä|Tallennettu ilman asettelua
    Profili per app|Applicazione|Rimuovi associazione|Esporta impostazioni|Scegli un EXE e un profilo. Si attiva con l’applicazione.|Batteria · Fn + Space|Batteria scarica|Salvato senza layout
    """)


    group("""
    Батарея в шапке|Заряд в подсказке трея|Показывать зарядку|Интервал опроса|Уведомления|0% отключает порог|Экономия заряда для анимаций с ПК|Включать при|Яркость от заданной|Заряжается|Заряжено|Пороги уведомлений|Экономия заряда|Яркость анимаций с ПК|Опрос, сек.
    Battery in header|Battery in tray tooltip|Show charging|Polling interval|Notifications|0% disables a threshold|Save power for PC effects|Activate at|Relative brightness|Charging|Fully charged|Alert thresholds|Battery saver|PC effect brightness|Polling, sec
    Bateria w nagłówku|Bateria w zasobniku|Pokaż ładowanie|Odstęp odczytu|Powiadomienia|0% wyłącza próg|Oszczędzanie energii dla efektów z PC|Włącz przy|Jasność względna|Ładowanie|Naładowano|Progi powiadomień|Oszczędzanie energii|Jasność efektów PC|Odczyt, s
    Akku in der Kopfzeile|Akku im Infobereich|Ladestatus anzeigen|Abfrageintervall|Benachrichtigungen|0% deaktiviert die Schwelle|Energiesparen für PC-Effekte|Aktivieren bei|Relative Helligkeit|Wird geladen|Vollständig geladen|Warnschwellen|Energiesparmodus|Helligkeit der PC-Effekte|Abfrage, Sek.
    Batterie dans l’en-tête|Batterie dans l’infobulle|Afficher la charge|Intervalle de lecture|Notifications|0% désactive le seuil|Économie pour les effets du PC|Activer à|Luminosité relative|En charge|Charge complète|Seuils d’alerte|Économie d’énergie|Luminosité des effets PC|Lecture, s
    Batería en cabecera|Batería en la bandeja|Mostrar carga|Intervalo de lectura|Notificaciones|0% desactiva el umbral|Ahorro para efectos del PC|Activar al|Brillo relativo|Cargando|Carga completa|Umbrales de aviso|Ahorro de batería|Brillo de efectos del PC|Intervalo, s
    Akku yläpalkissa|Akku ilmoitusalueella|Näytä lataus|Päivitysväli|Ilmoitukset|0% poistaa rajan käytöstä|Virransäästö PC-tehosteille|Ota käyttöön tasolla|Suhteellinen kirkkaus|Latautuu|Ladattu|Ilmoitusrajat|Virransäästö|PC-tehosteiden kirkkaus|Päivitysväli, s
    Batteria in alto|Batteria nell’area di notifica|Mostra ricarica|Intervallo di lettura|Notifiche|0% disattiva la soglia|Risparmio per effetti PC|Attiva al|Luminosità relativa|In carica|Carica completa|Soglie di avviso|Risparmio energetico|Luminosità effetti PC|Intervallo, s
    """)

    group("""
    Общие|Выбрать EXE…|Нет привязанных приложений
    General|Choose EXE…|No linked applications
    Ogólne|Wybierz EXE…|Brak powiązanych aplikacji
    Allgemein|EXE auswählen…|Keine verknüpften Anwendungen
    Général|Choisir un EXE…|Aucune application associée
    General|Elegir EXE…|No hay aplicaciones vinculadas
    Yleiset|Valitse EXE…|Ei liitettyjä sovelluksia
    Generali|Scegli EXE…|Nessuna applicazione associata
    """)

    group("""
    Конструктор|К списку эффектов|Сплошной цвет|Обычный|Сложение|Экран|Светлее|Умножение|Сохранить микс|Мои миксы|Добавить слой|Дублировать слой|Выше|Ниже|Удалить слой|Наложение|Непрозрачность|Свои клавиши|Клик по клавише меняет выделение|Клавиши слоя выбирай на схеме: щёлкай или веди мышью. Верхний слой рисуется поверх остальных.|До 32 миксов, до 40 символов|Нет сохранённых миксов
    Layer studio|Back to effects|Solid color|Normal|Add|Screen|Lighten|Multiply|Save mix|My mixes|Add layer|Duplicate layer|Move up|Move down|Delete layer|Blend mode|Opacity|Custom keys|Click a key to toggle selection|Pick the layer’s keys on the board: click or drag across them. The top layer is drawn over the others.|Up to 32 mixes, 40 characters each|No saved mixes
    Kreator|Lista efektów|Jednolity kolor|Normalny|Dodawanie|Ekran|Jaśniej|Mnożenie|Zapisz miks|Moje miksy|Dodaj warstwę|Powiel warstwę|W górę|W dół|Usuń warstwę|Mieszanie|Krycie|Własne klawisze|Kliknij klawisz, aby zmienić zaznaczenie|Klawisze warstwy wybierz na schemacie: klikaj lub przeciągaj. Górna warstwa jest rysowana nad pozostałymi.|Do 32 miksów po 40 znaków|Brak zapisanych miksów
    Ebeneneditor|Zur Effektliste|Einfarbig|Normal|Addieren|Negativ multiplizieren|Aufhellen|Multiplizieren|Mix speichern|Meine Mixe|Ebene hinzufügen|Ebene duplizieren|Nach oben|Nach unten|Ebene löschen|Mischmodus|Deckkraft|Eigene Tasten|Taste zum Auswählen anklicken|Tasten der Ebene im Schema wählen: klicken oder darüberziehen. Die oberste Ebene liegt über den anderen.|Bis zu 32 Mixe mit je 40 Zeichen|Keine Mixe gespeichert
    Créateur|Liste des effets|Couleur unie|Normal|Addition|Écran|Éclaircir|Produit|Enregistrer le mix|Mes mix|Ajouter un calque|Dupliquer le calque|Monter|Descendre|Supprimer le calque|Fusion|Opacité|Touches libres|Cliquer pour sélectionner une touche|Choisissez les touches du calque sur le schéma : cliquez ou glissez. Le calque du haut couvre les autres.|32 mix de 40 caractères maximum|Aucun mix enregistré
    Editor de capas|Volver a efectos|Color sólido|Normal|Sumar|Trama|Aclarar|Multiplicar|Guardar mezcla|Mis mezclas|Añadir capa|Duplicar capa|Subir|Bajar|Eliminar capa|Fusión|Opacidad|Teclas propias|Haz clic para seleccionar una tecla|Elige las teclas de la capa en el esquema: clic o arrastrar. La capa superior se dibuja sobre las demás.|Hasta 32 mezclas de 40 caracteres|No hay mezclas guardadas
    Tasomuokkain|Tehosteluettelo|Yhtenäinen väri|Normaali|Lisäävä|Rasteri|Vaalenna|Kerro|Tallenna yhdistelmä|Yhdistelmät|Lisää taso|Monista taso|Ylös|Alas|Poista taso|Sekoitus|Peittävyys|Omat näppäimet|Valitse näppäin napsauttamalla|Valitse tason näppäimet kaaviosta: napsauta tai vedä. Ylin taso piirretään muiden päälle.|Enintään 32 yhdistelmää ja 40 merkkiä|Ei tallennettuja yhdistelmiä
    Editor livelli|Elenco effetti|Colore uniforme|Normale|Somma|Scolora|Schiarisci|Moltiplica|Salva mix|I miei mix|Aggiungi livello|Duplica livello|Sposta su|Sposta giù|Elimina livello|Fusione|Opacità|Tasti scelti|Fai clic per selezionare un tasto|Scegli i tasti del livello sullo schema: clic o trascina. Il livello in alto copre gli altri.|Fino a 32 mix di 40 caratteri|Nessun mix salvato
    """)

    group("""
    Записать в клавиатуру|Микс играет без программы, по кабелю и через донгл|Без программы не работают|Включи хотя бы один слой|Записать остальные слои?|Записываю микс в клавиатуру…|Микс играет сам. Программу можно закрыть.|Микс из памяти клавиатуры|Микс играет, но не записался в память и пропадёт после выключения|Для записи микса нужна прошивка V7 или новее.|Клавиатура не приняла микс. Повтори.
    Save to keyboard|The mix plays without the app, by cable and over the receiver|These need the app|Turn on at least one layer|Save the other layers?|Saving the mix to the keyboard…|The mix plays on its own. You can close the app.|Mix from the keyboard|The mix is playing but was not saved and will be lost at power-off|Saving a mix requires firmware V7 or newer.|The keyboard rejected the mix. Try again.
    Zapisz w klawiaturze|Miks działa bez aplikacji, przez kabel i odbiornik|Wymagają aplikacji|Włącz co najmniej jedną warstwę|Zapisać pozostałe warstwy?|Zapisywanie miksu w klawiaturze…|Miks działa sam. Możesz zamknąć aplikację.|Miks z klawiatury|Miks działa, ale nie został zapisany i zniknie po wyłączeniu|Zapis miksu wymaga oprogramowania V7 lub nowszego.|Klawiatura odrzuciła miks. Spróbuj ponownie.
    In Tastatur speichern|Der Mix läuft ohne App, per Kabel und über den Empfänger|Benötigen die App|Mindestens eine Ebene einschalten|Übrige Ebenen speichern?|Mix wird in der Tastatur gespeichert…|Der Mix läuft selbstständig. Die App kann geschlossen werden.|Mix aus der Tastatur|Der Mix läuft, wurde aber nicht gespeichert und geht beim Ausschalten verloren|Zum Speichern ist Firmware V7 oder neuer erforderlich.|Die Tastatur hat den Mix abgelehnt. Bitte erneut versuchen.
    Enregistrer dans le clavier|Le mix fonctionne sans l’appli, par câble ou récepteur|Nécessitent l’appli|Activez au moins un calque|Enregistrer les autres calques ?|Enregistrement du mix dans le clavier…|Le mix fonctionne seul. Vous pouvez fermer l’appli.|Mix du clavier|Le mix fonctionne mais n’a pas été enregistré et sera perdu à l’extinction|L’enregistrement exige le micrologiciel V7 ou ultérieur.|Le clavier a refusé le mix. Réessayez.
    Guardar en el teclado|La mezcla funciona sin la app, por cable y con el receptor|Necesitan la app|Activa al menos una capa|¿Guardar las demás capas?|Guardando la mezcla en el teclado…|La mezcla funciona sola. Puedes cerrar la app.|Mezcla del teclado|La mezcla funciona, pero no se guardó y se perderá al apagar|Guardar una mezcla requiere firmware V7 o posterior.|El teclado rechazó la mezcla. Inténtalo de nuevo.
    Tallenna näppäimistöön|Yhdistelmä toimii ilman sovellusta, kaapelilla ja vastaanottimella|Vaativat sovelluksen|Ota käyttöön vähintään yksi taso|Tallennetaanko muut tasot?|Tallennetaan yhdistelmää näppäimistöön…|Yhdistelmä toimii itsenäisesti. Voit sulkea sovelluksen.|Yhdistelmä näppäimistöstä|Yhdistelmä toimii, mutta sitä ei tallennettu ja se katoaa sammutettaessa|Tallennus vaatii laiteohjelmiston V7 tai uudemman.|Näppäimistö hylkäsi yhdistelmän. Yritä uudelleen.
    Salva nella tastiera|Il mix funziona senza app, via cavo e con il ricevitore|Richiedono l’app|Attiva almeno un livello|Salvare gli altri livelli?|Salvataggio del mix nella tastiera…|Il mix funziona da solo. Puoi chiudere l’app.|Mix dalla tastiera|Il mix funziona ma non è stato salvato e andrà perso allo spegnimento|Per salvare serve il firmware V7 o successivo.|La tastiera ha rifiutato il mix. Riprova.
    """)

    group("""
    ● играет в клавиатуре|Играет в клавиатуре
    ● playing on the keyboard|Playing on the keyboard
    ● działa w klawiaturze|Działa w klawiaturze
    ● läuft in der Tastatur|Läuft in der Tastatur
    ● joué par le clavier|Joué par le clavier
    ● se ejecuta en el teclado|Se ejecuta en el teclado
    ● toimii näppäimistössä|Toimii näppäimistössä
    ● in esecuzione sulla tastiera|In esecuzione sulla tastiera
    """)

    group("""
    Гасить без нажатий|Только без кабеля. Любая клавиша включает подсветку.|Через, мин.|Подсветка погашена до нажатия|Подсветка включена
    Lights off when idle|On battery only. Any key turns the lights back on.|After, min|Lights are off until a key is pressed|Lights are on
    Gaś bez naciskania|Tylko bez kabla. Dowolny klawisz włącza podświetlenie.|Po, min|Podświetlenie zgaszone do naciśnięcia klawisza|Podświetlenie włączone
    Licht aus bei Inaktivität|Nur ohne Kabel. Jede Taste schaltet das Licht wieder ein.|Nach, Min.|Licht aus, bis eine Taste gedrückt wird|Licht ist an
    Éteindre sans activité|Sans câble uniquement. Toute touche rallume l’éclairage.|Après, min|Éclairage éteint jusqu’à la prochaine touche|Éclairage allumé
    Apagar sin actividad|Solo sin cable. Cualquier tecla vuelve a encender la luz.|Tras, min|Luz apagada hasta pulsar una tecla|Luz encendida
    Sammuta käyttämättömänä|Vain ilman kaapelia. Mikä tahansa näppäin sytyttää valot.|Viive, min|Valot sammutettu, kunnes painat näppäintä|Valot päällä
    Spegni se inattiva|Solo senza cavo. Qualsiasi tasto riaccende le luci.|Dopo, min|Luci spente fino alla pressione di un tasto|Luci accese
    """)
    group("""
    Сайт Wobkey|Выбрать файл…|Заводской образ найден|Скачай на сайте Wobkey файл RGB Firmware (Standard/Pro) и выбери его здесь. Запускать его не нужно.|Сначала выбери файл с сайта Wobkey|В этом файле нет заводской V0111
    Wobkey website|Choose file…|Factory image found|Download RGB Firmware (Standard/Pro) from the Wobkey website and choose it here. Do not run it.|First choose the file from the Wobkey website|This file does not contain factory V0111
    Strona Wobkey|Wybierz plik…|Znaleziono obraz fabryczny|Pobierz ze strony Wobkey plik RGB Firmware (Standard/Pro) i wybierz go tutaj. Nie uruchamiaj go.|Najpierw wybierz plik ze strony Wobkey|Ten plik nie zawiera fabrycznego V0111
    Wobkey-Website|Datei wählen…|Originalabbild gefunden|Lade RGB Firmware (Standard/Pro) von der Wobkey-Website und wähle die Datei hier aus. Nicht ausführen.|Wähle zuerst die Datei von der Wobkey-Website|Diese Datei enthält kein originales V0111
    Site Wobkey|Choisir un fichier…|Image d’origine trouvée|Téléchargez RGB Firmware (Standard/Pro) sur le site Wobkey et choisissez le fichier ici. Ne le lancez pas.|Choisissez d’abord le fichier du site Wobkey|Ce fichier ne contient pas la V0111 d’origine
    Web de Wobkey|Elegir archivo…|Imagen original encontrada|Descarga RGB Firmware (Standard/Pro) de la web de Wobkey y elígelo aquí. No lo ejecutes.|Primero elige el archivo de la web de Wobkey|Este archivo no contiene la V0111 original
    Wobkeyn sivusto|Valitse tiedosto…|Alkuperäinen ohjelmisto löytyi|Lataa RGB Firmware (Standard/Pro) Wobkeyn sivustolta ja valitse se tässä. Älä käynnistä sitä.|Valitse ensin Wobkeyn sivuston tiedosto|Tiedostossa ei ole alkuperäistä V0111-versiota
    Sito Wobkey|Scegli file…|Immagine originale trovata|Scarica RGB Firmware (Standard/Pro) dal sito Wobkey e scegli il file qui. Non eseguirlo.|Prima scegli il file dal sito Wobkey|Questo file non contiene la V0111 originale
    """)
    group("""
    Журнал ошибок|Открыть папку
    Error log|Open folder
    Dziennik błędów|Otwórz folder
    Fehlerprotokoll|Ordner öffnen
    Journal des erreurs|Ouvrir le dossier
    Registro de errores|Abrir carpeta
    Virheloki|Avaa kansio
    Registro errori|Apri cartella
    """)
    group("""
    Устройство|Модель|Сейчас играет|Задержка|Версия программы|Потеряно ответов|Проверить связь|Тест клавиш|Остановить тест|Проверено|Нажимай клавиши по одной. Fn не видна Windows.|Тест подсветки|Красный|Зелёный|Синий|Подсветка выключена на самой клавиатуре
    Device|Model|Playing now|Latency|App version|Lost replies|Check connection|Key test|Stop test|Checked|Press the keys one by one. Windows cannot see Fn.|Light test|Red|Green|Blue|The light is off on the keyboard itself
    Urządzenie|Model|Teraz działa|Opóźnienie|Wersja aplikacji|Utracone odpowiedzi|Sprawdź połączenie|Test klawiszy|Zakończ test|Sprawdzono|Naciskaj klawisze po kolei. Windows nie widzi Fn.|Test podświetlenia|Czerwony|Zielony|Niebieski|Podświetlenie jest wyłączone na klawiaturze
    Gerät|Modell|Läuft gerade|Latenz|App-Version|Verlorene Antworten|Verbindung prüfen|Tastentest|Test beenden|Geprüft|Drücke die Tasten einzeln. Windows sieht Fn nicht.|Lichttest|Rot|Grün|Blau|Das Licht ist an der Tastatur ausgeschaltet
    Appareil|Modèle|En cours|Latence|Version de l’appli|Réponses perdues|Tester la liaison|Test des touches|Arrêter le test|Vérifié|Appuyez sur les touches une par une. Windows ne voit pas Fn.|Test des LED|Rouge|Vert|Bleu|L’éclairage est éteint sur le clavier
    Dispositivo|Modelo|En marcha|Latencia|Versión de la app|Respuestas perdidas|Probar conexión|Prueba de teclas|Parar prueba|Comprobado|Pulsa las teclas una a una. Windows no ve Fn.|Prueba de luz|Rojo|Verde|Azul|La luz está apagada en el propio teclado
    Laite|Malli|Toiminnassa|Viive|Sovelluksen versio|Kadonneet vastaukset|Testaa yhteys|Näppäintesti|Lopeta testi|Tarkistettu|Paina näppäimiä yksi kerrallaan. Windows ei näe Fn-näppäintä.|Valotesti|Punainen|Vihreä|Sininen|Valot on sammutettu näppäimistöstä
    Dispositivo|Modello|In esecuzione|Latenza|Versione app|Risposte perse|Prova connessione|Test tasti|Ferma test|Verificati|Premi i tasti uno alla volta. Windows non vede Fn.|Test luci|Rosso|Verde|Blu|La luce è spenta sulla tastiera
    """)
    group("""
    Сохранить отчёт…|В отчёте нет нажатий и названий программ и профилей|Помощник подключения|Нет связи. Подключи клавиатуру.|Настройка клавиатуры|Три шага, и заработают свои цвета и анимации.|Подключи клавиатуру кабелем|Вставь кабель USB и выбери проводной режим: Fn + Tab → Esc.|Клавиатура отвечает через донгл. Для прошивки вставь кабель и выбери Fn + Tab → Esc.|Клавиатура подключена
    Save report…|The report has no key presses and no names of apps or profiles|Setup assistant|Offline. Connect the keyboard.|Keyboard setup|Three steps to your own colors and animations.|Connect the keyboard by cable|Plug in the USB cable and choose wired mode: Fn + Tab → Esc.|The keyboard answers over the receiver. To install firmware, plug in the cable and choose Fn + Tab → Esc.|Keyboard connected
    Zapisz raport…|Raport nie zawiera naciśnięć klawiszy ani nazw aplikacji i profili|Asystent połączenia|Brak połączenia. Podłącz klawiaturę.|Konfiguracja klawiatury|Trzy kroki do własnych kolorów i animacji.|Podłącz klawiaturę kablem|Podłącz kabel USB i wybierz tryb przewodowy: Fn + Tab → Esc.|Klawiatura odpowiada przez odbiornik. Aby wgrać firmware, podłącz kabel i wybierz Fn + Tab → Esc.|Klawiatura podłączona
    Bericht speichern…|Der Bericht enthält keine Tastendrücke und keine Namen von Apps oder Profilen|Einrichtungshilfe|Keine Verbindung. Tastatur anschließen.|Tastatur einrichten|Drei Schritte zu eigenen Farben und Animationen.|Tastatur per Kabel anschließen|USB-Kabel einstecken und Kabelmodus wählen: Fn + Tab → Esc.|Die Tastatur antwortet über den Empfänger. Für die Firmware Kabel einstecken und Fn + Tab → Esc wählen.|Tastatur verbunden
    Enregistrer le rapport…|Le rapport ne contient ni frappes ni noms d’applis ou de profils|Assistant de connexion|Hors ligne. Branchez le clavier.|Configuration du clavier|Trois étapes pour vos couleurs et animations.|Branchez le clavier par câble|Branchez le câble USB et choisissez le mode filaire : Fn + Tab → Esc.|Le clavier répond via le récepteur. Pour le micrologiciel, branchez le câble et choisissez Fn + Tab → Esc.|Clavier connecté
    Guardar informe…|El informe no incluye pulsaciones ni nombres de apps o perfiles|Asistente de conexión|Sin conexión. Conecta el teclado.|Configurar el teclado|Tres pasos para tus colores y animaciones.|Conecta el teclado por cable|Conecta el cable USB y elige el modo con cable: Fn + Tab → Esc.|El teclado responde por el receptor. Para el firmware, conecta el cable y elige Fn + Tab → Esc.|Teclado conectado
    Tallenna raportti…|Raportissa ei ole näppäinpainalluksia eikä sovellusten tai profiilien nimiä|Yhteysapuri|Ei yhteyttä. Liitä näppäimistö.|Näppäimistön käyttöönotto|Kolme vaihetta omiin väreihin ja animaatioihin.|Liitä näppäimistö kaapelilla|Kytke USB-kaapeli ja valitse langallinen tila: Fn + Tab → Esc.|Näppäimistö vastaa vastaanottimen kautta. Asenna ohjelmisto kaapelilla: valitse Fn + Tab → Esc.|Näppäimistö yhdistetty
    Salva rapporto…|Il rapporto non contiene tasti premuti né nomi di app o profili|Assistente connessione|Nessuna connessione. Collega la tastiera.|Configurazione tastiera|Tre passaggi per i tuoi colori e le animazioni.|Collega la tastiera via cavo|Collega il cavo USB e scegli la modalità cablata: Fn + Tab → Esc.|La tastiera risponde tramite il ricevitore. Per il firmware collega il cavo e scegli Fn + Tab → Esc.|Tastiera collegata
    """)
    group("""
    Выбери файл с сайта Wobkey|Установи прошивку|Прошивка уже установлена, файл не нужен|Прошивка Rainy Studio установлена|Без неё свои цвета и анимации не работают. Не отключай кабель до конца установки.|Пропустить|Начать
    Choose the file from the Wobkey website|Install the firmware|The firmware is already installed, no file needed|Rainy Studio firmware is installed|Your own colors and animations need it. Keep the cable connected until it finishes.|Skip|Start
    Wybierz plik ze strony Wobkey|Zainstaluj firmware|Firmware jest już zainstalowany, plik nie jest potrzebny|Firmware Rainy Studio jest zainstalowany|Bez niego własne kolory i animacje nie działają. Nie odłączaj kabla do końca instalacji.|Pomiń|Zaczynamy
    Datei von der Wobkey-Website wählen|Firmware installieren|Firmware ist schon installiert, keine Datei nötig|Rainy-Studio-Firmware ist installiert|Eigene Farben und Animationen brauchen sie. Kabel bis zum Ende nicht abziehen.|Überspringen|Loslegen
    Choisissez le fichier du site Wobkey|Installez le micrologiciel|Micrologiciel déjà installé, aucun fichier requis|Le micrologiciel Rainy Studio est installé|Vos couleurs et animations en ont besoin. Gardez le câble branché jusqu’à la fin.|Passer|Commencer
    Elige el archivo de la web de Wobkey|Instala el firmware|El firmware ya está instalado, no hace falta el archivo|El firmware de Rainy Studio está instalado|Tus colores y animaciones lo necesitan. No quites el cable hasta el final.|Omitir|Empezar
    Valitse Wobkeyn sivuston tiedosto|Asenna laiteohjelmisto|Ohjelmisto on jo asennettu, tiedostoa ei tarvita|Rainy Studion ohjelmisto on asennettu|Omat värit ja animaatiot tarvitsevat sen. Älä irrota kaapelia ennen kuin asennus on valmis.|Ohita|Aloita
    Scegli il file dal sito Wobkey|Installa il firmware|Il firmware è già installato, il file non serve|Il firmware Rainy Studio è installato|Serve per i tuoi colori e le animazioni. Non scollegare il cavo fino alla fine.|Salta|Inizia
    """)
    group("""
    Обновления|Проверить обновления|Проверять раз в день|Программа обращается только к GitHub. Если выключить, проверка идёт лишь по кнопке.|Установлена последняя версия|Доступна версия|Проверяю обновления…|Скачать и установить|Скачать архив|Скачиваю…|Страница выпусков
    Updates|Check for updates|Check once a day|The app contacts GitHub only. When this is off, it checks only when you click the button.|You have the latest version|New version available:|Checking for updates…|Download and install|Download archive|Downloading…|Releases page
    Aktualizacje|Sprawdź aktualizacje|Sprawdzaj raz dziennie|Aplikacja łączy się tylko z GitHubem. Po wyłączeniu sprawdza tylko po kliknięciu przycisku.|Masz najnowszą wersję|Dostępna wersja|Sprawdzam aktualizacje…|Pobierz i zainstaluj|Pobierz archiwum|Pobieranie…|Strona wydań
    Updates|Nach Updates suchen|Einmal täglich suchen|Die App kontaktiert nur GitHub. Ist dies aus, sucht sie nur per Knopfdruck.|Du hast die neueste Version|Neue Version verfügbar:|Suche nach Updates…|Laden und installieren|Archiv laden|Wird geladen…|Release-Seite
    Mises à jour|Rechercher des mises à jour|Vérifier une fois par jour|L’appli contacte seulement GitHub. Si désactivé, la vérification se fait uniquement avec le bouton.|Vous avez la dernière version|Nouvelle version disponible :|Recherche en cours…|Télécharger et installer|Télécharger l’archive|Téléchargement…|Page des versions
    Actualizaciones|Buscar actualizaciones|Comprobar una vez al día|La app solo se conecta a GitHub. Si está desactivado, solo comprueba al pulsar el botón.|Tienes la última versión|Nueva versión disponible:|Buscando actualizaciones…|Descargar e instalar|Descargar archivo|Descargando…|Página de versiones
    Päivitykset|Tarkista päivitykset|Tarkista kerran päivässä|Sovellus ottaa yhteyden vain GitHubiin. Kun tämä on pois päältä, se tarkistaa vain painikkeesta.|Sinulla on uusin versio|Uusi versio saatavilla:|Tarkistetaan päivityksiä…|Lataa ja asenna|Lataa arkisto|Ladataan…|Julkaisusivu
    Aggiornamenti|Cerca aggiornamenti|Controlla una volta al giorno|L’app contatta solo GitHub. Se disattivato, controlla solo quando premi il pulsante.|Hai la versione più recente|Nuova versione disponibile:|Ricerca aggiornamenti…|Scarica e installa|Scarica archivio|Download in corso…|Pagina delle versioni
    """)
    group("""
    Не удалось проверить обновления|Не удалось скачать обновление|Подпись файла не совпала. Установка отменена.|У этого выпуска нет подписи. Скачай его со страницы выпусков.|Файл скачан и проверен|Программа закроется и откроется установщик. Настройки сохранятся, их копия ляжет в папку backups.
    Could not check for updates|Could not download the update|The file signature does not match. Installation cancelled.|This release is not signed. Download it from the releases page.|File downloaded and verified|The app will close and the installer will open. Your settings stay, and a copy goes to the backups folder.
    Nie udało się sprawdzić aktualizacji|Nie udało się pobrać aktualizacji|Podpis pliku się nie zgadza. Instalacja anulowana.|To wydanie nie ma podpisu. Pobierz je ze strony wydań.|Plik pobrany i sprawdzony|Aplikacja się zamknie i otworzy się instalator. Ustawienia zostaną, a ich kopia trafi do folderu backups.
    Updates konnten nicht geprüft werden|Update konnte nicht geladen werden|Die Dateisignatur stimmt nicht. Installation abgebrochen.|Dieses Release ist nicht signiert. Lade es von der Release-Seite.|Datei geladen und geprüft|Die App wird geschlossen und das Installationsprogramm geöffnet. Einstellungen bleiben, eine Kopie liegt im Ordner backups.
    Impossible de vérifier les mises à jour|Impossible de télécharger la mise à jour|La signature du fichier ne correspond pas. Installation annulée.|Cette version n’est pas signée. Téléchargez-la depuis la page des versions.|Fichier téléchargé et vérifié|L’appli va se fermer et l’installateur s’ouvrira. Vos paramètres restent, avec une copie dans le dossier backups.
    No se pudieron comprobar las actualizaciones|No se pudo descargar la actualización|La firma del archivo no coincide. Instalación cancelada.|Esta versión no está firmada. Descárgala desde la página de versiones.|Archivo descargado y verificado|La app se cerrará y se abrirá el instalador. Los ajustes se conservan, con una copia en la carpeta backups.
    Päivityksiä ei voitu tarkistaa|Päivitystä ei voitu ladata|Tiedoston allekirjoitus ei täsmää. Asennus peruttiin.|Tätä julkaisua ei ole allekirjoitettu. Lataa se julkaisusivulta.|Tiedosto ladattu ja tarkistettu|Sovellus sulkeutuu ja asennusohjelma avautuu. Asetukset säilyvät, ja niiden kopio tallennetaan backups-kansioon.
    Impossibile cercare aggiornamenti|Impossibile scaricare l’aggiornamento|La firma del file non corrisponde. Installazione annullata.|Questa versione non è firmata. Scaricala dalla pagina delle versioni.|File scaricato e verificato|L’app si chiuderà e si aprirà il programma di installazione. Le impostazioni restano, con una copia nella cartella backups.
    """)
    group("""
    Играть|Миксы|Микс 1|Микс 2|Микс 3|Микс 4|Микс 5|Следующий микс|Микс вкл / выкл|Миксы в клавиатуре|Читаю миксы…|Записать|Записать текущий микс сюда|Открыть в конструкторе|Назначить Fn + 1…5|Пусто|Заменить микс в этом слоте?
    Play|Mixes|Mix 1|Mix 2|Mix 3|Mix 4|Mix 5|Next mix|Mix on / off|Mixes in the keyboard|Reading mixes…|Store|Store the current mix here|Open in the constructor|Assign Fn + 1…5|Empty|Replace the mix in this slot?
    Odtwórz|Miksy|Miks 1|Miks 2|Miks 3|Miks 4|Miks 5|Następny miks|Miks wł. / wył.|Miksy w klawiaturze|Odczytuję miksy…|Zapisz tu|Zapisz tu bieżący miks|Otwórz w konstruktorze|Przypisz Fn + 1…5|Puste|Zastąpić miks w tym miejscu?
    Abspielen|Mixe|Mix 1|Mix 2|Mix 3|Mix 4|Mix 5|Nächster Mix|Mix ein / aus|Mixe in der Tastatur|Mixe werden gelesen…|Ablegen|Aktuellen Mix hier ablegen|Im Baukasten öffnen|Fn + 1…5 belegen|Leer|Mix auf diesem Platz ersetzen?
    Lire|Mix|Mix 1|Mix 2|Mix 3|Mix 4|Mix 5|Mix suivant|Mix marche / arrêt|Mix dans le clavier|Lecture des mix…|Écrire|Écrire le mix actuel ici|Ouvrir dans le constructeur|Affecter Fn + 1…5|Vide|Remplacer le mix de cet emplacement ?
    Reproducir|Mezclas|Mezcla 1|Mezcla 2|Mezcla 3|Mezcla 4|Mezcla 5|Mezcla siguiente|Mezcla sí / no|Mezclas en el teclado|Leyendo mezclas…|Grabar|Grabar aquí la mezcla actual|Abrir en el constructor|Asignar Fn + 1…5|Vacío|¿Reemplazar la mezcla de este lugar?
    Toista|Yhdistelmät|Yhdistelmä 1|Yhdistelmä 2|Yhdistelmä 3|Yhdistelmä 4|Yhdistelmä 5|Seuraava yhdistelmä|Yhdistelmä päälle / pois|Yhdistelmät näppäimistössä|Luetaan yhdistelmiä…|Tallenna|Tallenna nykyinen yhdistelmä tähän|Avaa rakentajassa|Määritä Fn + 1…5|Tyhjä|Korvataanko tämän paikan yhdistelmä?
    Avvia|Mix|Mix 1|Mix 2|Mix 3|Mix 4|Mix 5|Mix successivo|Mix sì / no|Mix nella tastiera|Lettura dei mix…|Scrivi|Scrivi qui il mix attuale|Apri nel costruttore|Assegna Fn + 1…5|Vuoto|Sostituire il mix in questa posizione?
    """)
    group("""
    Микс выбран на клавиатуре|Нужна прошивка V10. Она есть в настройках.|Клавиша микса включает его, а повторное нажатие возвращает штатный эффект.|Эти клавиши заняты, их назначение не изменено|Готово: Fn + 1…5 переключают миксы, даже без программы.
    Mix chosen on the keyboard|Firmware V10 is needed. You find it in the settings.|A mix key turns the mix on. Pressing it again brings back the built-in effect.|These keys are taken and were left as they are|Done: Fn + 1…5 switch mixes, even without the app.
    Miks wybrany na klawiaturze|Potrzebny jest firmware V10. Znajdziesz go w ustawieniach.|Klawisz miksu włącza go, a ponowne naciśnięcie przywraca wbudowany efekt.|Te klawisze są zajęte i nie zostały zmienione|Gotowe: Fn + 1…5 przełączają miksy, także bez aplikacji.
    Mix an der Tastatur gewählt|Firmware V10 wird benötigt. Du findest sie in den Einstellungen.|Eine Mix-Taste schaltet den Mix ein. Erneutes Drücken bringt den eingebauten Effekt zurück.|Diese Tasten sind belegt und blieben unverändert|Fertig: Fn + 1…5 wechseln die Mixe, auch ohne App.
    Mix choisi au clavier|Le micrologiciel V10 est nécessaire. Il se trouve dans les paramètres.|Une touche de mix l’active. Un nouvel appui rétablit l’effet intégré.|Ces touches sont occupées et n’ont pas été modifiées|C’est fait : Fn + 1…5 changent de mix, même sans l’appli.
    Mezcla elegida en el teclado|Se necesita el firmware V10. Está en los ajustes.|Una tecla de mezcla la activa. Al pulsarla otra vez vuelve el efecto integrado.|Estas teclas están ocupadas y no se han cambiado|Listo: Fn + 1…5 cambian de mezcla, también sin la app.
    Yhdistelmä valittu näppäimistöltä|Tarvitaan laiteohjelmisto V10. Se löytyy asetuksista.|Yhdistelmänäppäin kytkee sen päälle. Uusi painallus palauttaa sisäisen tehosteen.|Nämä näppäimet ovat käytössä, eikä niitä muutettu|Valmis: Fn + 1…5 vaihtavat yhdistelmää myös ilman sovellusta.
    Mix scelto sulla tastiera|Serve il firmware V10. Lo trovi nelle impostazioni.|Un tasto mix lo attiva. Premendolo di nuovo torna l’effetto integrato.|Questi tasti sono occupati e non sono stati modificati|Fatto: Fn + 1…5 cambiano mix, anche senza app.
    """)
    group("""
    Готовые композиции|Сияние и звёзды|Океан и дождь|Костёр|Ночной город|Киберпанк|Цифровой код|Цветение сакуры|Глубокий космос|Вулкан|Гроза|Для игр|Неоновый вихрь|Праздник|Дискотека|Тихий вечер
    Ready-made mixes|Aurora and stars|Ocean and rain|Campfire|Night city|Cyberpunk|Digital code|Cherry blossom|Deep space|Volcano|Thunderstorm|For games|Neon helix|Celebration|Disco|Quiet evening
    Gotowe miksy|Zorza i gwiazdy|Ocean i deszcz|Ognisko|Nocne miasto|Cyberpunk|Cyfrowy kod|Kwitnąca wiśnia|Głęboki kosmos|Wulkan|Burza|Do gier|Neonowa spirala|Święto|Dyskoteka|Cichy wieczór
    Fertige Mixe|Polarlicht, Sterne|Ozean und Regen|Lagerfeuer|Stadt bei Nacht|Cyberpunk|Digitaler Code|Kirschblüte|Tiefer Weltraum|Vulkan|Gewitter|Für Spiele|Neonspirale|Feier|Disco|Ruhiger Abend
    Mix prêts à l’emploi|Aurore et étoiles|Océan et pluie|Feu de camp|Ville la nuit|Cyberpunk|Code numérique|Cerisier en fleur|Espace lointain|Volcan|Orage|Pour jouer|Hélice néon|Fête|Disco|Soirée calme
    Mezclas listas|Aurora y estrellas|Océano y lluvia|Hoguera|Ciudad nocturna|Ciberpunk|Código digital|Cerezo en flor|Espacio profundo|Volcán|Tormenta|Para jugar|Hélice de neón|Celebración|Discoteca|Noche tranquila
    Valmiit yhdistelmät|Revontulitaivas|Meri ja sade|Nuotio|Yön kaupunki|Kyberpunk|Digikoodi|Kirsikankukat|Syvä avaruus|Tulivuori|Ukkonen|Peleihin|Neonkierre|Juhla|Disko|Hiljainen ilta
    Mix pronti|Aurora e stelle|Oceano e pioggia|Falò|Città di notte|Cyberpunk|Codice digitale|Ciliegi in fiore|Spazio profondo|Vulcano|Temporale|Per giocare|Elica al neon|Festa|Discoteca|Sera tranquilla
    """)
    group("""
    Профиль .rainy|Микс|Раскладка клавиш|Что сохранить в файл?|Что взять из файла?|Профиль загружен|Перетащи слой, чтобы поменять порядок|Программа прочитает её из клавиатуры|Перед записью программа покажет изменения|Раскраска, микс и раскладка в одном файле. Файл .rainy можно перетащить в окно программы.
    .rainy profile|Mix|Key layout|What should go into the file?|What should be taken from the file?|Profile loaded|Drag a layer to change the order|The app reads it from the keyboard|The app shows the changes before writing|Colors, mix and layout in one file. A .rainy file can be dropped onto the app window.
    Profil .rainy|Miks|Układ klawiszy|Co zapisać w pliku?|Co wziąć z pliku?|Profil wczytany|Przeciągnij warstwę, aby zmienić kolejność|Aplikacja odczyta go z klawiatury|Przed zapisem aplikacja pokaże zmiany|Kolory, miks i układ w jednym pliku. Plik .rainy można upuścić na okno aplikacji.
    .rainy-Profil|Mix|Tastenbelegung|Was soll in die Datei?|Was soll aus der Datei übernommen werden?|Profil geladen|Ebene ziehen, um die Reihenfolge zu ändern|Die App liest sie aus der Tastatur|Vor dem Schreiben zeigt die App die Änderungen|Farben, Mix und Belegung in einer Datei. Eine .rainy-Datei kann auf das Fenster gezogen werden.
    Profil .rainy|Mix|Disposition des touches|Que mettre dans le fichier ?|Que prendre dans le fichier ?|Profil chargé|Glissez un calque pour changer l’ordre|L’appli la lit depuis le clavier|L’appli montre les changements avant d’écrire|Couleurs, mix et disposition dans un seul fichier. Un fichier .rainy peut être déposé sur la fenêtre.
    Perfil .rainy|Mezcla|Distribución de teclas|¿Qué guardar en el archivo?|¿Qué tomar del archivo?|Perfil cargado|Arrastra una capa para cambiar el orden|La app la lee del teclado|La app muestra los cambios antes de escribir|Colores, mezcla y distribución en un solo archivo. Puedes soltar un archivo .rainy en la ventana.
    .rainy-profiili|Yhdistelmä|Näppäinasettelu|Mitä tiedostoon tallennetaan?|Mitä tiedostosta otetaan?|Profiili ladattu|Vaihda järjestystä vetämällä tasoa|Sovellus lukee sen näppäimistöstä|Sovellus näyttää muutokset ennen kirjoitusta|Värit, yhdistelmä ja asettelu yhdessä tiedostossa. .rainy-tiedoston voi pudottaa ikkunaan.
    Profilo .rainy|Mix|Layout dei tasti|Cosa salvare nel file?|Cosa prendere dal file?|Profilo caricato|Trascina un livello per cambiare l’ordine|L’app lo legge dalla tastiera|L’app mostra le modifiche prima di scrivere|Colori, mix e layout in un solo file. Un file .rainy può essere trascinato nella finestra.
    """)
    group("""
    Это не профиль Rainy Studio|Профиль создан в более новой версии программы|Выбери другую папку и файл .rainy|Не удалось прочитать раскладку. Подключи клавиатуру и повтори.
    This is not a Rainy Studio profile|The profile was made with a newer version of the app|Choose another folder and a .rainy file|Could not read the layout. Connect the keyboard and try again.
    To nie jest profil Rainy Studio|Profil utworzono w nowszej wersji aplikacji|Wybierz inny folder i plik .rainy|Nie udało się odczytać układu. Podłącz klawiaturę i spróbuj ponownie.
    Das ist kein Rainy-Studio-Profil|Das Profil stammt aus einer neueren App-Version|Wähle einen anderen Ordner und eine .rainy-Datei|Belegung konnte nicht gelesen werden. Tastatur anschließen und erneut versuchen.
    Ce n’est pas un profil Rainy Studio|Ce profil vient d’une version plus récente de l’appli|Choisissez un autre dossier et un fichier .rainy|Impossible de lire la disposition. Connectez le clavier et réessayez.
    Esto no es un perfil de Rainy Studio|El perfil se creó con una versión más nueva de la app|Elige otra carpeta y un archivo .rainy|No se pudo leer la distribución. Conecta el teclado e inténtalo de nuevo.
    Tämä ei ole Rainy Studio -profiili|Profiili on tehty sovelluksen uudemmalla versiolla|Valitse toinen kansio ja .rainy-tiedosto|Asettelua ei voitu lukea. Yhdistä näppäimistö ja yritä uudelleen.
    Questo non è un profilo Rainy Studio|Il profilo è stato creato con una versione più recente dell’app|Scegli un’altra cartella e un file .rainy|Impossibile leggere il layout. Collega la tastiera e riprova.
    """)
    group("""
    Слой не виден: выбери ему клавиши
    The layer is invisible: choose keys for it
    Warstwa jest niewidoczna: wybierz jej klawisze
    Ebene unsichtbar: Tasten für sie wählen
    Calque invisible : choisissez ses touches
    Capa invisible: elige sus teclas
    Taso ei näy: valitse sille näppäimet
    Livello invisibile: scegli i suoi tasti
    """)
    group("""
    Заводская прошивка: доступны штатные эффекты и раскладка|Заводская прошивка не показывает превью|в настройках есть V10
    Factory firmware: built-in effects and key layout are available|The factory firmware has no preview|V10 is in the settings
    Fabryczny firmware: dostępne są wbudowane efekty i układ klawiszy|Fabryczny firmware nie ma podglądu|V10 jest w ustawieniach
    Werksfirmware: eingebaute Effekte und Tastenbelegung sind verfügbar|Die Werksfirmware hat keine Vorschau|V10 in den Einstellungen
    Micrologiciel d’usine : effets intégrés et disposition disponibles|Le micrologiciel d’usine n’a pas d’aperçu|V10 dans les paramètres
    Firmware de fábrica: efectos integrados y distribución disponibles|El firmware de fábrica no tiene vista previa|V10 en los ajustes
    Tehdasohjelmisto: sisäiset tehosteet ja asettelu käytettävissä|Tehdasohjelmistossa ei ole esikatselua|V10 on asetuksissa
    Firmware di fabbrica: effetti integrati e layout disponibili|Il firmware di fabbrica non ha anteprima|V10 nelle impostazioni
    """)
    group("""
    Клавиатура готова|Готовые эффекты и свои слои|Свой цвет для каждой клавиши|Новые действия для клавиш
    Your keyboard is ready|Ready effects and your own layers|A color of its own for every key|New actions for the keys
    Klawiatura jest gotowa|Gotowe efekty i własne warstwy|Osobny kolor dla każdego klawisza|Nowe działania klawiszy
    Deine Tastatur ist bereit|Fertige Effekte und eigene Ebenen|Eine eigene Farbe für jede Taste|Neue Aktionen für Tasten
    Votre clavier est prêt|Des effets prêts et vos calques|Une couleur pour chaque touche|De nouvelles actions pour les touches
    Tu teclado está listo|Efectos listos y tus propias capas|Un color para cada tecla|Nuevas acciones para las teclas
    Näppäimistö on valmis|Valmiit tehosteet ja omat tasot|Oma väri joka näppäimelle|Uudet toiminnot näppäimille
    La tastiera è pronta|Effetti pronti e livelli tuoi|Un colore per ogni tasto|Nuove azioni per i tasti
    """)
    group("""
    Установить прошивку|Эффекты с ПК и конструктор заработают после установки прошивки.|Слоёв пока нет. Нажми «+» слева.
    Install firmware|PC effects and the layer studio need the firmware.|No layers yet. Press “+” on the left.
    Zainstaluj firmware|Efekty z PC i studio warstw wymagają firmware.|Nie ma jeszcze warstw. Naciśnij „+” po lewej.
    Firmware installieren|PC-Effekte und das Ebenenstudio brauchen die Firmware.|Noch keine Ebenen. Drücke links auf „+“.
    Installer le firmware|Les effets PC et le studio de calques ont besoin du micrologiciel.|Pas encore de calques. Appuyez sur « + » à gauche.
    Instalar firmware|Los efectos de PC y el estudio de capas necesitan el firmware.|Aún no hay capas. Pulsa «+» a la izquierda.
    Asenna ohjelmisto|PC-tehosteet ja tasostudio tarvitsevat laiteohjelmiston.|Ei vielä tasoja. Paina vasemmalta ”+”.
    Installa firmware|Gli effetti PC e lo studio livelli richiedono il firmware.|Ancora nessun livello. Premi «+» a sinistra.
    """)
    group("""
    Макросы|Макрос|Новый макрос|Создать макрос|Удалить макрос|Название макроса|Шаги|Клавиша|Текст|Пауза|Паузы|ПАУЗЫ|ПОВТОР|Повтор макроса|Проверить|мс
    Macros|Macro|New macro|Create a macro|Delete macro|Macro name|Steps|Key|Text|Pause|Pauses|PAUSES|REPEAT|Macro repeat|Test|ms
    Makra|Makro|Nowe makro|Utwórz makro|Usuń makro|Nazwa makra|Kroki|Klawisz|Tekst|Pauza|Pauzy|PAUZY|POWTARZANIE|Powtarzanie makra|Wypróbuj|ms
    Makros|Makro|Neues Makro|Makro erstellen|Makro löschen|Name des Makros|Schritte|Taste|Text|Pause|Pausen|PAUSEN|WIEDERHOLUNG|Makro wiederholen|Testen|ms
    Macros|Macro|Nouvelle macro|Créer une macro|Supprimer la macro|Nom de la macro|Étapes|Touche|Texte|Pause|Pauses|PAUSES|RÉPÉTITION|Répétition de la macro|Tester|ms
    Macros|Macro|Nueva macro|Crear una macro|Eliminar macro|Nombre de la macro|Pasos|Tecla|Texto|Pausa|Pausas|PAUSAS|REPETICIÓN|Repetición de la macro|Probar|ms
    Makrot|Makro|Uusi makro|Luo makro|Poista makro|Makron nimi|Vaiheet|Näppäin|Teksti|Tauko|Tauot|TAUOT|TOISTO|Makron toisto|Kokeile|ms
    Macro|Macro|Nuova macro|Crea una macro|Elimina macro|Nome della macro|Passi|Tasto|Testo|Pausa|Pause|PAUSE|RIPETIZIONE|Ripetizione della macro|Prova|ms
    """)
    group("""
    В клавиатуре|Через программу|Клавиша не выбрана|Клавиатура не подключена|Память клавиатуры|Записать мои|Взять из клавиатуры|Макросы в клавиатуре отличаются от копии на этом ПК
    In the keyboard|Through the app|No key chosen|Keyboard not connected|Keyboard memory|Keep mine|Take the keyboard’s|The macros in the keyboard differ from the copy on this PC
    W klawiaturze|Przez program|Nie wybrano klawisza|Klawiatura nie jest podłączona|Pamięć klawiatury|Zapisz moje|Weź z klawiatury|Makra w klawiaturze różnią się od kopii na tym komputerze
    In der Tastatur|Über die App|Keine Taste gewählt|Tastatur nicht verbunden|Tastaturspeicher|Meine behalten|Aus der Tastatur|Die Makros in der Tastatur weichen von der Kopie auf diesem PC ab
    Dans le clavier|Par l’appli|Aucune touche choisie|Clavier non connecté|Mémoire du clavier|Garder les miennes|Prendre celles du clavier|Les macros du clavier diffèrent de la copie sur ce PC
    En el teclado|Con la app|Tecla sin elegir|Teclado no conectado|Memoria del teclado|Usar las mías|Usar las del teclado|Las macros del teclado difieren de la copia de este PC
    Näppäimistössä|Sovelluksessa|Näppäintä ei ole valittu|Näppäimistöä ei ole yhdistetty|Näppäimistön muisti|Pidä omani|Ota näppäimistöstä|Näppäimistön makrot eroavat tämän tietokoneen kopiosta
    Nella tastiera|Tramite l’app|Nessun tasto scelto|Tastiera non collegata|Memoria della tastiera|Tieni le mie|Prendi dalla tastiera|Le macro nella tastiera sono diverse dalla copia su questo PC
    """)
    group("""
    Макрос нажимает клавиши за тебя|Сочетания, текст, щелчки мыши, запуск программ. Одной клавишей.|Щёлкни клавишу, которая запустит макрос. Ещё раз, чтобы убрать.|Много нажатий одной клавишей
    A macro presses keys for you|Shortcuts, text, mouse clicks, programs. All with one key.|Click the key that will start the macro. Click it again to remove.|Many presses with one key
    Makro naciska klawisze za ciebie|Skróty, tekst, kliknięcia myszy, programy. Jednym klawiszem.|Kliknij klawisz, który uruchomi makro. Kliknij ponownie, aby usunąć.|Wiele naciśnięć jednym klawiszem
    Ein Makro drückt Tasten für dich|Kürzel, Text, Mausklicks, Programme. Mit einer Taste.|Klicke die Taste an, die das Makro startet. Noch einmal zum Entfernen.|Viele Anschläge mit einer Taste
    Une macro appuie sur les touches pour vous|Raccourcis, texte, clics, programmes. Avec une seule touche.|Cliquez sur la touche qui lancera la macro. Encore une fois pour l’enlever.|Plusieurs frappes avec une touche
    Una macro pulsa las teclas por ti|Atajos, texto, clics, programas. Con una sola tecla.|Haz clic en la tecla que iniciará la macro. Otra vez para quitarla.|Muchas pulsaciones con una tecla
    Makro painaa näppäimiä puolestasi|Pikanäppäimet, teksti, hiiren napsautukset, ohjelmat. Yhdellä näppäimellä.|Napsauta näppäintä, joka käynnistää makron. Poista napsauttamalla uudelleen.|Monta painallusta yhdellä näppäimellä
    Una macro preme i tasti per te|Scorciatoie, testo, clic, programmi. Con un solo tasto.|Fai clic sul tasto che avvierà la macro. Ancora una volta per toglierlo.|Tante pressioni con un tasto
    """)
    group("""
    Записать нажатия|Остановить запись|Программа или сайт|Изменить шаг|Дублировать шаг|Удалить шаг   Delete|Держать|Отпустить|Нажать|Другая клавиша
    Record keys|Stop recording|Program or website|Edit step|Duplicate step|Delete step   Delete|Hold|Release|Press|Another key
    Nagraj klawisze|Zatrzymaj nagrywanie|Program lub strona|Zmień krok|Powiel krok|Usuń krok   Delete|Przytrzymaj|Puść|Naciśnij|Inny klawisz
    Tasten aufnehmen|Aufnahme beenden|Programm oder Website|Schritt ändern|Schritt duplizieren|Schritt löschen   Entf|Halten|Loslassen|Drücken|Andere Taste
    Enregistrer les touches|Arrêter l’enregistrement|Programme ou site|Modifier l’étape|Dupliquer l’étape|Supprimer l’étape   Suppr|Maintenir|Relâcher|Appuyer|Autre touche
    Grabar teclas|Parar la grabación|Programa o sitio|Editar paso|Duplicar paso|Eliminar paso   Supr|Mantener|Soltar|Pulsar|Otra tecla
    Nauhoita näppäimet|Lopeta nauhoitus|Ohjelma tai sivusto|Muokkaa vaihetta|Monista vaihe|Poista vaihe   Delete|Pidä pohjassa|Vapauta|Paina|Toinen näppäin
    Registra i tasti|Ferma la registrazione|Programma o sito|Modifica passo|Duplica passo|Elimina passo   Canc|Tieni premuto|Rilascia|Premi|Altro tasto
    """)
    group("""
    Программа|Программы|Сайт|Выбрать программу…|Адрес сайта…|Адрес страницы|Сколько миллисекунд ждать|Что напечатать|Шагов колеса, вниз с минусом
    Program|Programs|Website|Choose a program…|Website address…|Page address|How many milliseconds to wait|What to type|Wheel steps, negative is down
    Program|Programy|Strona|Wybierz program…|Adres strony…|Adres|Ile milisekund czekać|Co wpisać|Kroki kółka, w dół z minusem
    Programm|Programme|Website|Programm wählen…|Adresse der Website…|Adresse der Seite|Wie viele Millisekunden warten|Was getippt wird|Radschritte, nach unten mit Minus
    Programme|Programmes|Site|Choisir un programme…|Adresse du site…|Adresse de la page|Combien de millisecondes attendre|Que saisir|Crans de molette, négatif vers le bas
    Programa|Programas|Sitio|Elegir un programa…|Dirección del sitio…|Dirección de la página|Cuántos milisegundos esperar|Qué escribir|Pasos de la rueda, abajo con menos
    Ohjelma|Ohjelmat|Sivusto|Valitse ohjelma…|Sivuston osoite…|Sivun osoite|Montako millisekuntia odotetaan|Mitä kirjoitetaan|Rullan askeleet, alas miinuksella
    Programma|Programmi|Sito|Scegli un programma…|Indirizzo del sito…|Indirizzo della pagina|Quanti millisecondi aspettare|Che cosa scrivere|Scatti della rotella, in giù col meno
    """)
    group("""
    Левая кнопка мыши|Правая кнопка мыши|Средняя кнопка мыши|Кнопка мыши «Назад»|Кнопка мыши «Вперёд»
    Left mouse button|Right mouse button|Middle mouse button|Mouse button “Back”|Mouse button “Forward”
    Lewy przycisk myszy|Prawy przycisk myszy|Środkowy przycisk myszy|Przycisk myszy „Wstecz”|Przycisk myszy „Dalej”
    Linke Maustaste|Rechte Maustaste|Mittlere Maustaste|Maustaste „Zurück“|Maustaste „Vorwärts“
    Bouton gauche de la souris|Bouton droit de la souris|Bouton central de la souris|Bouton « Précédent » de la souris|Bouton « Suivant » de la souris
    Botón izquierdo del ratón|Botón derecho del ratón|Botón central del ratón|Botón «Atrás» del ratón|Botón «Adelante» del ratón
    Hiiren vasen painike|Hiiren oikea painike|Hiiren keskipainike|Hiiren Takaisin-painike|Hiiren Eteenpäin-painike
    Tasto sinistro del mouse|Tasto destro del mouse|Tasto centrale del mouse|Tasto «Indietro» del mouse|Tasto «Avanti» del mouse
    """)
    group("""
    Один раз|Несколько раз|Пока держу клавишу|Включить / выключить|Сколько раз|Промежуток, мс|Паузы как при записи|Одинаковые паузы|Без пауз|Длина, мс|Применить к шагам
    Once|Several times|While held|Switch on / off|How many times|Gap, ms|Pauses as recorded|Equal pauses|No pauses|Length, ms|Apply to the steps
    Raz|Kilka razy|Gdy trzymam klawisz|Włącz / wyłącz|Ile razy|Odstęp, ms|Jak w nagraniu|Równe pauzy|Bez pauz|Długość, ms|Zastosuj do kroków
    Einmal|Mehrmals|Solange gehalten|Ein / aus|Wie oft|Abstand, ms|Wie aufgenommen|Gleiche Pausen|Ohne Pausen|Länge, ms|Auf Schritte anwenden
    Une fois|Plusieurs fois|Touche maintenue|Marche / arrêt|Combien de fois|Intervalle, ms|Pauses d’origine|Pauses égales|Sans pauses|Durée, ms|Appliquer aux étapes
    Una vez|Varias veces|Al mantener la tecla|Encender / apagar|Cuántas veces|Intervalo, ms|Como se grabaron|Pausas iguales|Sin pausas|Duración, ms|Aplicar a los pasos
    Kerran|Monta kertaa|Kun pohjassa|Päälle / pois|Montako kertaa|Väli, ms|Kuten nauhoitettu|Yhtä pitkät tauot|Ei taukoja|Pituus, ms|Käytä vaiheisiin
    Una volta|Più volte|Finché premuto|Attiva / disattiva|Quante volte|Intervallo, ms|Pause registrate|Pause uguali|Senza pause|Durata, ms|Applica ai passi
    """)
    group("""
    Windows не разрешила запись клавиш|Нажми клавишу или сочетание|Идёт запись. Нажимай клавиши, потом останови её кнопкой|Записано шагов|Ничего не записано|Макрос сыграет через 3 секунды. Перейди в нужное окно.
    Windows did not allow key recording|Press a key or a combination|Recording. Press your keys, then stop with the button|Steps recorded|Nothing was recorded|The macro plays in 3 seconds. Switch to the window you need.
    Windows nie pozwolił nagrywać klawiszy|Naciśnij klawisz lub kombinację|Nagrywanie. Naciskaj klawisze, potem zatrzymaj przyciskiem|Nagrane kroki|Nic nie nagrano|Makro zagra za 3 sekundy. Przejdź do właściwego okna.
    Windows hat die Tastenaufnahme nicht erlaubt|Drücke eine Taste oder Kombination|Aufnahme läuft. Drücke die Tasten und beende sie mit dem Knopf|Aufgenommene Schritte|Nichts aufgenommen|Das Makro spielt in 3 Sekunden. Wechsle ins gewünschte Fenster.
    Windows n’a pas autorisé l’enregistrement|Appuyez sur une touche ou une combinaison|Enregistrement. Appuyez sur les touches, puis arrêtez avec le bouton|Étapes enregistrées|Rien n’a été enregistré|La macro démarre dans 3 secondes. Passez à la fenêtre voulue.
    Windows no permitió grabar las teclas|Pulsa una tecla o combinación|Grabando. Pulsa las teclas y luego para con el botón|Pasos grabados|No se grabó nada|La macro empieza en 3 segundos. Cambia a la ventana que quieras.
    Windows ei sallinut näppäinten nauhoitusta|Paina näppäintä tai yhdistelmää|Nauhoitetaan. Paina näppäimiä ja lopeta painikkeella|Nauhoitettuja vaiheita|Mitään ei nauhoitettu|Makro alkaa 3 sekunnin kuluttua. Siirry haluamaasi ikkunaan.
    Windows non ha permesso la registrazione dei tasti|Premi un tasto o una combinazione|Registrazione in corso. Premi i tasti, poi ferma col pulsante|Passi registrati|Non è stato registrato nulla|La macro parte tra 3 secondi. Passa alla finestra giusta.
    """)
    group("""
    Этот макрос записан другой программой. Он работает, но шаги показать нельзя.|Клавиатура печатает текст в той раскладке, которая включена в Windows. Любой язык печатает вариант «Через программу».|Пока макрос играет, не запускай другой: клавиша может остаться нажатой, пока её не нажмёшь снова.
    Another program wrote this macro. It works, but its steps cannot be shown.|The keyboard types text in the layout that is on in Windows. “Through the app” types any language.|Do not start another macro while this one plays: a key may stay down until you press it again.
    To makro zapisał inny program. Działa, ale nie da się pokazać kroków.|Klawiatura pisze tekst w układzie włączonym w Windows. Opcja „Przez program” pisze w każdym języku.|Nie uruchamiaj innego makra, gdy to działa: klawisz może zostać wciśnięty, aż naciśniesz go ponownie.
    Dieses Makro hat ein anderes Programm geschrieben. Es funktioniert, aber seine Schritte lassen sich nicht zeigen.|Die Tastatur tippt Text im Layout, das in Windows aktiv ist. „Über die App“ tippt jede Sprache.|Starte kein anderes Makro, solange dieses spielt: Eine Taste kann gedrückt bleiben, bis du sie erneut drückst.
    Cette macro vient d’un autre programme. Elle fonctionne, mais ses étapes ne peuvent pas être affichées.|Le clavier saisit le texte dans la disposition active de Windows. « Par l’appli » saisit toutes les langues.|Ne lancez pas une autre macro pendant celle-ci : une touche peut rester enfoncée jusqu’au prochain appui.
    Otro programa grabó esta macro. Funciona, pero no se pueden mostrar sus pasos.|El teclado escribe con la distribución activa en Windows. «Con la app» escribe en cualquier idioma.|No inicies otra macro mientras suena esta: una tecla puede quedar pulsada hasta que la pulses de nuevo.
    Toinen ohjelma on tallentanut tämän makron. Se toimii, mutta vaiheita ei voi näyttää.|Näppäimistö kirjoittaa Windowsissa valitulla asettelulla. ”Sovelluksessa” kirjoittaa millä tahansa kielellä.|Älä käynnistä toista makroa tämän aikana: näppäin voi jäädä pohjaan, kunnes painat sitä uudelleen.
    Questa macro è stata scritta da un altro programma. Funziona, ma i passi non si possono mostrare.|La tastiera scrive con il layout attivo in Windows. «Tramite l’app» scrive in qualsiasi lingua.|Non avviare un’altra macro durante questa: un tasto può restare premuto finché non lo premi di nuovo.
    """)
    group("""
    Макрос живёт в клавиатуре и работает без программы на любом компьютере.|Макрос работает, пока Rainy Studio открыта, в том числе в трее. В окна, запущенные от администратора, Windows его не пускает.|Второе нажатие клавиши останавливает его.|Не храни в макросах пароли. В сетевых играх макросы могут быть запрещены.
    The macro lives in the keyboard and works on any computer without the app.|The macro works while Rainy Studio is open, also in the tray. Windows keeps it out of windows run as administrator.|A second press of the key stops it.|Do not keep passwords in macros. Online games may forbid macros.
    Makro jest w klawiaturze i działa bez programu na każdym komputerze.|Makro działa, gdy Rainy Studio jest otwarte, także w zasobniku. Windows nie wpuszcza go do okien uruchomionych jako administrator.|Drugie naciśnięcie klawisza je zatrzymuje.|Nie trzymaj haseł w makrach. Gry sieciowe mogą zabraniać makr.
    Das Makro liegt in der Tastatur und läuft ohne App an jedem Computer.|Das Makro läuft, solange Rainy Studio offen ist, auch im Infobereich. In Fenster mit Administratorrechten lässt Windows es nicht.|Ein zweiter Tastendruck stoppt es.|Speichere keine Passwörter in Makros. Onlinespiele können Makros verbieten.
    La macro est dans le clavier et fonctionne sans l’appli sur tout ordinateur.|La macro fonctionne tant que Rainy Studio est ouvert, même dans la zone de notification. Windows la bloque dans les fenêtres lancées en administrateur.|Un second appui sur la touche l’arrête.|Ne gardez pas de mots de passe dans les macros. Les jeux en ligne peuvent les interdire.
    La macro vive en el teclado y funciona sin la app en cualquier ordenador.|La macro funciona mientras Rainy Studio está abierta, también en la bandeja. Windows no la deja entrar en ventanas de administrador.|Una segunda pulsación de la tecla la detiene.|No guardes contraseñas en macros. Los juegos en línea pueden prohibirlas.
    Makro on näppäimistössä ja toimii ilman sovellusta millä tahansa tietokoneella.|Makro toimii, kun Rainy Studio on auki, myös ilmaisinalueella. Windows ei päästä sitä järjestelmänvalvojan ikkunoihin.|Toinen painallus pysäyttää sen.|Älä säilytä salasanoja makroissa. Verkkopelit voivat kieltää makrot.
    La macro vive nella tastiera e funziona senza app su qualsiasi computer.|La macro funziona finché Rainy Studio è aperto, anche nell’area di notifica. Windows la blocca nelle finestre avviate come amministratore.|Una seconda pressione del tasto la ferma.|Non tenere password nelle macro. I giochi online possono vietarle.
    """)
    group("""
    Подключи клавиатуру, чтобы записать макросы|Подключи клавиатуру: макрос нужно убрать и из неё|Сначала выбери, какие макросы оставить|Сначала добавь в макрос шаги|Удалить макрос? Его клавиши снова станут обычными.
    Connect the keyboard to save the macros|Connect the keyboard: the macro has to leave it too|First choose which macros to keep|First add steps to the macro|Delete the macro? Its keys become ordinary again.
    Podłącz klawiaturę, aby zapisać makra|Podłącz klawiaturę: makro trzeba usunąć także z niej|Najpierw wybierz, które makra zostawić|Najpierw dodaj kroki do makra|Usunąć makro? Jego klawisze znów będą zwykłe.
    Verbinde die Tastatur, um die Makros zu speichern|Verbinde die Tastatur: Das Makro muss auch dort gelöscht werden|Wähle zuerst, welche Makros bleiben|Füge dem Makro zuerst Schritte hinzu|Makro löschen? Seine Tasten werden wieder normal.
    Connectez le clavier pour enregistrer les macros|Connectez le clavier : la macro doit aussi en être retirée|Choisissez d’abord les macros à garder|Ajoutez d’abord des étapes à la macro|Supprimer la macro ? Ses touches redeviennent normales.
    Conecta el teclado para guardar las macros|Conecta el teclado: la macro también debe borrarse de él|Primero elige qué macros conservar|Primero añade pasos a la macro|¿Eliminar la macro? Sus teclas volverán a ser normales.
    Yhdistä näppäimistö makrojen tallentamiseksi|Yhdistä näppäimistö: makro on poistettava myös siitä|Valitse ensin, mitkä makrot säilytetään|Lisää makroon ensin vaiheita|Poistetaanko makro? Sen näppäimet palaavat tavallisiksi.
    Collega la tastiera per salvare le macro|Collega la tastiera: la macro va tolta anche da lì|Prima scegli quali macro tenere|Prima aggiungi passi alla macro|Eliminare la macro? I suoi tasti torneranno normali.
    """)
    group("""
    Файл макросов был повреждён, он сохранён как macros-broken.json|Макрос переведён в программу|Макросы добавлены. Проверь шаги и назначь клавиши.|В этом файле нет макросов|Макросов может быть не больше 200
    The macros file was damaged, it is kept as macros-broken.json|The macro moved to the app|Macros added. Check the steps and assign keys.|This file has no macros|There can be up to 200 macros
    Plik makr był uszkodzony, zachowano go jako macros-broken.json|Makro przeniesiono do programu|Dodano makra. Sprawdź kroki i przypisz klawisze.|W tym pliku nie ma makr|Może być najwyżej 200 makr
    Die Makrodatei war beschädigt und liegt jetzt als macros-broken.json|Das Makro läuft jetzt über die App|Makros hinzugefügt. Prüfe die Schritte und weise Tasten zu.|Diese Datei enthält keine Makros|Es sind höchstens 200 Makros möglich
    Le fichier des macros était endommagé, il est gardé sous macros-broken.json|La macro passe par l’appli|Macros ajoutées. Vérifiez les étapes et attribuez des touches.|Ce fichier ne contient pas de macros|200 macros au maximum
    El archivo de macros estaba dañado, se guardó como macros-broken.json|La macro pasó a la app|Macros añadidas. Revisa los pasos y asigna teclas.|Este archivo no tiene macros|Puede haber hasta 200 macros
    Makrotiedosto oli vioittunut, se on tallessa nimellä macros-broken.json|Makro siirtyi sovellukseen|Makrot lisätty. Tarkista vaiheet ja valitse näppäimet.|Tässä tiedostossa ei ole makroja|Makroja voi olla enintään 200
    Il file delle macro era danneggiato, è conservato come macros-broken.json|La macro è passata all’app|Macro aggiunte. Controlla i passi e assegna i tasti.|Questo file non contiene macro|Ci possono essere al massimo 200 macro
    """)
    group("""
    Windows не пропустила нажатия макроса|Клавишу макроса уже использует другая программа|Программа из макроса не найдена|Остановить макросы|Макросы записаны в клавиатуру и проверены|Макросы прочитаны с клавиатуры
    Windows blocked the macro’s key presses|Another program already uses the macro’s key|The macro’s program was not found|Stop macros|Macros saved to the keyboard and verified|Macros read from the keyboard
    Windows zablokował naciśnięcia makra|Klawisza makra używa już inny program|Nie znaleziono programu z makra|Zatrzymaj makra|Makra zapisane w klawiaturze i sprawdzone|Makra odczytane z klawiatury
    Windows hat die Tastendrücke des Makros blockiert|Ein anderes Programm nutzt die Taste des Makros schon|Das Programm aus dem Makro wurde nicht gefunden|Makros stoppen|Makros in der Tastatur gespeichert und geprüft|Makros aus der Tastatur gelesen
    Windows a bloqué les frappes de la macro|Un autre programme utilise déjà la touche de la macro|Le programme de la macro est introuvable|Arrêter les macros|Macros enregistrées dans le clavier et vérifiées|Macros lues depuis le clavier
    Windows bloqueó las pulsaciones de la macro|Otro programa ya usa la tecla de la macro|No se encontró el programa de la macro|Detener macros|Macros guardadas en el teclado y comprobadas|Macros leídas del teclado
    Windows esti makron painallukset|Toinen ohjelma käyttää jo makron näppäintä|Makron ohjelmaa ei löytynyt|Pysäytä makrot|Makrot tallennettu näppäimistöön ja tarkistettu|Makrot luettu näppäimistöstä
    Windows ha bloccato i tasti della macro|Un altro programma usa già il tasto della macro|Il programma della macro non è stato trovato|Ferma le macro|Macro salvate nella tastiera e verificate|Macro lette dalla tastiera
    """)
    group("""
    В клавиатуре заняты все 16 мест для макросов|В макросе может быть до 500 шагов|Заняты все клавиши F13–F24, которыми запускаются макросы программы|Клавиатура печатает только латинские буквы, цифры и знаки|Клавиши F13–F24 запускают макросы программы, поэтому нажимать их она не может
    All 16 macro places in the keyboard are taken|A macro can have up to 500 steps|All of F13–F24, which start the app’s macros, are taken|The keyboard types only Latin letters, digits and signs|F13–F24 start the app’s macros, so the app cannot press them
    Wszystkie 16 miejsc na makra w klawiaturze jest zajętych|Makro może mieć do 500 kroków|Zajęte są wszystkie klawisze F13–F24, które uruchamiają makra programu|Klawiatura pisze tylko litery łacińskie, cyfry i znaki|Klawisze F13–F24 uruchamiają makra programu, więc nie może on ich naciskać
    Alle 16 Makroplätze der Tastatur sind belegt|Ein Makro kann bis zu 500 Schritte haben|Alle Tasten F13–F24, die Makros der App starten, sind belegt|Die Tastatur tippt nur lateinische Buchstaben, Ziffern und Zeichen|F13–F24 starten die Makros der App, deshalb kann sie diese nicht drücken
    Les 16 places de macros du clavier sont prises|Une macro peut avoir jusqu’à 500 étapes|Toutes les touches F13–F24, qui lancent les macros de l’appli, sont prises|Le clavier ne saisit que lettres latines, chiffres et signes|F13–F24 lancent les macros de l’appli, elle ne peut donc pas les presser
    Los 16 lugares para macros del teclado están ocupados|Una macro puede tener hasta 500 pasos|Todas las teclas F13–F24, que inician las macros de la app, están ocupadas|El teclado solo escribe letras latinas, cifras y signos|F13–F24 inician las macros de la app, así que no puede pulsarlas
    Näppäimistön kaikki 16 makropaikkaa ovat käytössä|Makrossa voi olla enintään 500 vaihetta|Kaikki sovelluksen makrot käynnistävät näppäimet F13–F24 ovat käytössä|Näppäimistö kirjoittaa vain latinalaisia kirjaimia, numeroita ja merkkejä|F13–F24 käynnistävät sovelluksen makrot, joten se ei voi painaa niitä
    Tutti i 16 posti per le macro nella tastiera sono occupati|Una macro può avere fino a 500 passi|Tutti i tasti F13–F24, che avviano le macro dell’app, sono occupati|La tastiera scrive solo lettere latine, cifre e segni|F13–F24 avviano le macro dell’app, quindi non può premerli
    """)
    group("""
    Макросы не помещаются в клавиатуру. Сократи их или переведи один в программу.|Мультимедийные клавиши доступны только через программу|Мышь, программы и сайты доступны только через программу|Повторять макрос умеет только программа|Такой шаг для макроса не подходит|Этот макрос записан другой программой, его шаги неизвестны
    The macros do not fit in the keyboard. Shorten them or move one to the app.|Media keys work only through the app|Mouse, programs and websites work only through the app|Only the app can repeat a macro|This step does not suit a macro|Another program wrote this macro, its steps are unknown
    Makra nie mieszczą się w klawiaturze. Skróć je lub przenieś jedno do programu.|Klawisze multimedialne działają tylko przez program|Mysz, programy i strony działają tylko przez program|Tylko program potrafi powtarzać makro|Taki krok nie pasuje do makra|To makro zapisał inny program, jego kroki są nieznane
    Die Makros passen nicht in die Tastatur. Kürze sie oder verlege eins in die App.|Medientasten gehen nur über die App|Maus, Programme und Websites gehen nur über die App|Nur die App kann ein Makro wiederholen|Dieser Schritt passt nicht in ein Makro|Dieses Makro hat ein anderes Programm geschrieben, seine Schritte sind unbekannt
    Les macros ne tiennent pas dans le clavier. Raccourcissez-les ou passez-en une à l’appli.|Les touches multimédias ne marchent que par l’appli|Souris, programmes et sites ne marchent que par l’appli|Seule l’appli peut répéter une macro|Cette étape ne convient pas à une macro|Cette macro vient d’un autre programme, ses étapes sont inconnues
    Las macros no caben en el teclado. Acórtalas o pasa una a la app.|Las teclas multimedia solo funcionan con la app|Ratón, programas y sitios solo funcionan con la app|Solo la app puede repetir una macro|Este paso no sirve para una macro|Otro programa grabó esta macro, sus pasos son desconocidos
    Makrot eivät mahdu näppäimistöön. Lyhennä niitä tai siirrä yksi sovellukseen.|Medianäppäimet toimivat vain sovelluksen kautta|Hiiri, ohjelmat ja sivustot toimivat vain sovelluksen kautta|Vain sovellus voi toistaa makroa|Tämä vaihe ei sovi makroon|Toinen ohjelma on tallentanut tämän makron, sen vaiheet ovat tuntemattomia
    Le macro non entrano nella tastiera. Accorciale o sposta una nell’app.|I tasti multimediali funzionano solo tramite l’app|Mouse, programmi e siti funzionano solo tramite l’app|Solo l’app può ripetere una macro|Questo passo non è adatto a una macro|Questa macro è stata scritta da un altro programma, i passi sono sconosciuti
    """)
    group("""
    Клавиатура не сообщила о памяти для макросов|Макросы в клавиатуре изменились. Обнови и повтори.|Макросы не записались. Нажми «Записать» ещё раз.
    The keyboard reported no memory for macros|The macros in the keyboard have changed. Refresh and try again.|The macros were not saved. Press “Save” again.
    Klawiatura nie zgłosiła pamięci na makra|Makra w klawiaturze się zmieniły. Odśwież i spróbuj ponownie.|Makra nie zostały zapisane. Naciśnij „Zapisz” ponownie.
    Die Tastatur meldet keinen Speicher für Makros|Die Makros in der Tastatur haben sich geändert. Aktualisiere und versuche es erneut.|Die Makros wurden nicht gespeichert. Drücke noch einmal „Speichern“.
    Le clavier n’a pas signalé de mémoire pour les macros|Les macros du clavier ont changé. Actualisez et réessayez.|Les macros n’ont pas été enregistrées. Appuyez encore sur « Enregistrer ».
    El teclado no informó de memoria para macros|Las macros del teclado han cambiado. Actualiza y repite.|Las macros no se guardaron. Pulsa «Guardar» otra vez.
    Näppäimistö ei ilmoittanut makromuistia|Näppäimistön makrot ovat muuttuneet. Päivitä ja yritä uudelleen.|Makroja ei tallennettu. Paina ”Tallenna” uudelleen.
    La tastiera non ha segnalato memoria per le macro|Le macro nella tastiera sono cambiate. Aggiorna e riprova.|Le macro non sono state salvate. Premi di nuovo «Salva».
    """)
    group("""
    Тема|Тёмная|Светлая|Как в Windows
    Theme|Dark|Light|Same as Windows
    Motyw|Ciemny|Jasny|Jak w Windows
    Design|Dunkel|Hell|Wie in Windows
    Thème|Sombre|Clair|Comme Windows
    Tema|Oscuro|Claro|Como en Windows
    Teema|Tumma|Vaalea|Kuten Windowsissa
    Tema|Scuro|Chiaro|Come in Windows
    """)
    group("""
    Макросы продолжают работать. Чтобы выйти совсем, нажми «Выход» в меню значка.|Макросы слишком большие. Сократи текст.
    Your macros keep working. To quit, press “Exit” in the icon menu.|The macros are too big. Shorten the text.
    Makra nadal działają. Aby zakończyć, wybierz „Wyjdź” w menu ikony.|Makra są za duże. Skróć tekst.
    Deine Makros laufen weiter. Zum Beenden wähle „Beenden“ im Symbolmenü.|Die Makros sind zu groß. Kürze den Text.
    Vos macros continuent de fonctionner. Pour quitter, choisissez « Quitter » dans le menu de l’icône.|Les macros sont trop volumineuses. Raccourcissez le texte.
    Tus macros siguen funcionando. Para salir, pulsa «Salir» en el menú del icono.|Las macros son demasiado grandes. Acorta el texto.
    Makrot toimivat edelleen. Lopeta valitsemalla kuvakkeen valikosta ”Lopeta”.|Makrot ovat liian suuria. Lyhennä tekstiä.
    Le tue macro continuano a funzionare. Per uscire, premi «Esci» nel menu dell’icona.|Le macro sono troppo grandi. Accorcia il testo.
    """)


select_language(LANG)
