from copy import deepcopy
from PySide6.QtCore import Qt, QSignalBlocker, QSize
from PySide6.QtWidgets import (QWidget,QHBoxLayout,QVBoxLayout,QListWidget,QListWidgetItem,
                               QComboBox,QPushButton,QLabel,QInputDialog,QMenu,QMessageBox)
import layers
import mix as onboard
import protocol
from languages import tr
from profiles import GROUPS
from widgets import SmoothSlider


class LayerPanel(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.index = 0
        self.mix = layers.Stack(layers.initial())
        self.presets = {}
        box = QVBoxLayout(self)
        box.setContentsMargins(0,0,0,0)
        box.setSpacing(6)

        def row():
            line = QHBoxLayout()
            line.setSpacing(4)
            box.addLayout(line)
            return line

        def button(line, label, tip, callback):
            b = QPushButton(tr(label))
            b.setToolTip(tr(tip))
            b.setAccessibleName(tr(tip))
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet("padding:4px 5px;border-radius:8px;")
            b.clicked.connect(lambda:callback())
            line.addWidget(b,1)
            return b

        def combo(name):
            field = QComboBox()
            field.setAccessibleName(tr(name))
            field.setFocusPolicy(Qt.NoFocus)
            field.setMinimumWidth(0)
            field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.addWidget(field)
            return field

        line = row()
        button(line,"Сохранить","Сохранить микс",self.save)
        button(line,"Открыть","Мои миксы",self.open_menu)
        line = row()
        line.addWidget(QLabel(tr("Слои")))
        line.addStretch()
        self.count = QLabel()
        self.count.setObjectName("sub")
        line.addWidget(self.count)
        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setStyleSheet("QListWidget::item {padding:5px 3px;}")
        self.list.currentRowChanged.connect(self.choose)
        self.list.itemChanged.connect(self.visibility)
        box.addWidget(self.list,1)
        line = row()
        self.plus = button(line,"+","Добавить слой",lambda:self.insert(False))
        self.duplicate = button(line,"×2","Дублировать слой",lambda:self.insert(True))
        self.up = button(line,"↑","Выше",lambda:self.move(-1))
        self.down = button(line,"↓","Ниже",lambda:self.move(1))
        self.remove = button(line,"−","Удалить слой",self.delete)
        self.effect = combo("Эффект")
        self.effect.activated.connect(self.replace)
        self.zone = combo("Клавиши")
        self.zone.activated.connect(self.select_zone)
        self.blend = combo("Наложение")
        self.blend.activated.connect(lambda i:self.change("blend",i))
        line = row()
        line.addWidget(QLabel(tr("Непрозрачность")))
        line.addStretch()
        self.pct = QLabel()
        line.addWidget(self.pct)
        self.opacity = SmoothSlider()
        self.opacity.setRange(0,100)
        self.opacity.setAccessibleName(tr("Непрозрачность"))
        self.opacity.valueChanged.connect(self.set_opacity)
        box.addWidget(self.opacity)
        line = row()
        button(line,"Записать в клавиатуру","Микс играет без программы, по кабелю и через донгл",self.keep)
        self.retranslate()

    @property
    def item(self):
        return self.mix.items[self.index]

    def restore(self, cfg):
        self.mix = layers.Stack(layers.checked(cfg.get("stack")))
        saved = cfg.get("mixes",{})
        self.presets = {n:layers.checked(data) for n,data in list(saved.items())[:32]
                        if isinstance(n,str) and 0<len(n)<=40} if isinstance(saved,dict) else {}
        self.index = 0
        self.rebuild()

    def retranslate(self):
        self.effect.setToolTip(tr("Эффект"))
        self.blend.setToolTip(tr("Наложение"))
        self.effect.clear()
        for e in layers.OPTIONS:
            self.effect.addItem(tr(e.name), e.id)
        self.zone.clear()
        for name in ("Все","WASD","Стрелки","F1–F12","Цифры","Свои клавиши"):
            self.zone.addItem(tr(name),name)
        self.blend.clear()
        self.blend.addItems([tr(m) for m in layers.MODES])
        self.rebuild()

    def rebuild(self):
        with QSignalBlocker(self.list):
            self.list.clear()
            for item in self.mix.items:
                title = tr(layers.CATALOG[item["effect"]].name)
                row = QListWidgetItem(title)
                row.setSizeHint(QSize(150,30))
                row.setToolTip(title)
                row.setCheckState(Qt.Checked if item["enabled"] else Qt.Unchecked)
                self.list.addItem(row)
            self.list.setCurrentRow(self.index)
        self.sync()

    def sync(self):
        n = len(self.mix.items)
        self.count.setText(f"{n} / {layers.LIMIT}")
        self.up.setEnabled(self.index>0)
        self.down.setEnabled(self.index<n-1)
        self.remove.setEnabled(n>1)
        self.plus.setEnabled(n<layers.LIMIT)
        self.duplicate.setEnabled(n<layers.LIMIT)
        self.effect.setCurrentIndex(self.effect.findData(self.item["effect"]))
        self.blend.setCurrentIndex(self.item["blend"])
        self.update_zone()
        with QSignalBlocker(self.opacity):
            self.opacity.setValue(self.item["opacity"])
        self.pct.setText(f'{self.item["opacity"]}%')

    def update_zone(self):
        keys = set(self.item["keys"])
        name = next((name for name,ids in GROUPS.items() if ids==keys),"Свои клавиши")
        self.zone.setItemText(5,tr("Свои клавиши")+f" ({len(keys)})")
        self.zone.setCurrentIndex(self.zone.findData(name))
        if hasattr(self.owner,"board") and self.owner.pc_kind()==-1:
            self.owner.board.select(keys if len(keys)<81 else set())
        self.zone.setToolTip(tr("Клик по клавише меняет выделение"))

    def select_zone(self, i):
        self.item["keys"] = sorted(GROUPS.get(self.zone.itemData(i),set()))
        self.update_zone()
        self.owner.save_timer.start()

    def key(self, k):
        keys = set(self.item["keys"])
        if len(keys)==81:
            keys.clear()
        self.item["keys"] = sorted(keys ^ {k})
        self.update_zone()
        self.owner.save_timer.start()

    def visibility(self, row):
        self.mix.items[self.list.row(row)]["enabled"] = row.checkState()==Qt.Checked
        self.owner.refresh()
        self.owner.save_timer.start()

    def choose(self,i):
        if i>=0:
            self.index = i
            self.sync()
            self.owner.show_cfg()
            self.owner.refresh()

    def change(self,key,value):
        self.item[key] = value
        self.owner.save_timer.start()

    def set_opacity(self,v):
        self.change("opacity",v)
        self.pct.setText(f"{v}%")

    def changed(self):
        self.mix.cache = {id(i):self.mix.cache[id(i)] for i in self.mix.items if id(i) in self.mix.cache}
        self.rebuild()
        self.owner.show_cfg()
        self.owner.refresh()
        self.owner.save_timer.start()

    def replace(self,i):
        key = self.effect.itemData(i)
        if key != self.item["effect"]:
            self.item.update(effect=key,params={})
            self.changed()

    def insert(self,duplicate):
        if len(self.mix.items)<layers.LIMIT:
            item = deepcopy(self.item) if duplicate else layers.layer("stars",75)
            self.mix.items.insert(self.index,item)
            self.changed()

    def move(self,step):
        items = self.mix.items
        target = self.index+step
        if 0<=target<len(items):
            items.insert(target,items.pop(self.index))
            self.index = target
            self.changed()

    def delete(self):
        if len(self.mix.items)>1:
            self.mix.items.pop(self.index)
            self.index = min(self.index,len(self.mix.items)-1)
            self.changed()

    def save(self):
        name,ok = QInputDialog.getText(self,tr("Сохранить микс"),tr("Название профиля"))
        name = name.strip()
        if not ok or not name:
            return
        if len(name)>40 or (name not in self.presets and len(self.presets)>=32):
            QMessageBox.information(self,tr("Мои миксы"),tr("До 32 миксов, до 40 символов"))
            return
        if name in self.presets and QMessageBox.question(self,tr("Сохранить микс"),tr("Заменить")+"?",
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        self.presets[name] = deepcopy(self.mix.items)
        self.owner.host.persist()

    def keep(self):
        """The mix moves into the keyboard's memory: into the only place there is
        (firmware V7), or into one of five (V9)."""
        host = self.owner.host
        if protocol.LINK.streamer.version >= 9:
            from slots import Slots
            host.slots = Slots(self)
            host.slots.read()
            host.slots.exec()
            host.slots = None
            return
        blob = self.packed()
        if blob is not None:
            host.keep_mix(blob)

    def packed(self):
        """The mix for the keyboard, None when there is nothing to store."""
        host = self.owner.host
        items = self.mix.items
        blob = onboard.pack(items,host.board.colors)
        lost = ", ".join(tr(n) for n in dict.fromkeys(onboard.missing(items)))
        if blob is None:
            QMessageBox.information(self,tr("Записать в клавиатуру"),
                                    tr("Без программы не работают") + ": " + lost if lost else tr("Включи хотя бы один слой"))
            return None
        if lost and QMessageBox.question(self,tr("Записать в клавиатуру"),
                tr("Без программы не работают") + ": " + lost + "\n" + tr("Записать остальные слои?"),
                QMessageBox.Yes|QMessageBox.No,QMessageBox.Yes)!=QMessageBox.Yes:
            return None
        return blob

    def show_items(self, items):
        """Opens a mix that came from elsewhere, after the same checks as a saved one."""
        self.mix = layers.Stack(layers.checked(items))
        self.index = 0
        self.changed()

    def open_menu(self):
        menu = QMenu(self)
        if not self.presets:
            menu.addAction(tr("Нет сохранённых миксов")).setEnabled(False)
        for name in self.presets:
            menu.addAction(name.replace("&","&&"),lambda checked=False,n=name:self.load(n))
        if self.presets:
            menu.addSeparator()
            remove = menu.addMenu(tr("Удалить"))
            for name in self.presets:
                remove.addAction(name.replace("&","&&"),lambda checked=False,n=name:self.discard(n))
        menu.exec(self.mapToGlobal(self.rect().topLeft()))

    def discard(self,name):
        if QMessageBox.question(self,tr("Мои миксы"),tr("Удалить")+"?",
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            del self.presets[name]
            self.owner.host.persist()

    def load(self,name):
        self.mix = layers.Stack(deepcopy(self.presets[name]))
        self.index = 0
        self.changed()

