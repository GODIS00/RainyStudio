from copy import deepcopy
from PySide6.QtCore import Qt, QPoint, QSignalBlocker, QSize, Signal
from PySide6.QtWidgets import (QApplication,QWidget,QHBoxLayout,QVBoxLayout,QListWidget,QListWidgetItem,
                               QComboBox,QPushButton,QLabel,QInputDialog,QMenu,QMessageBox)
import fx
import layers
import mix as onboard
import protocol
import theme
from languages import tr
from profiles import GROUPS
from widgets import SmoothSlider


class LayerList(QListWidget):
    """A row dragged up or down changes places with the others at once."""
    carried = Signal(int,int)
    dropped = Signal()
    grip = None  # height at which a row was taken
    moving = False

    def mousePressEvent(self,event):
        at = event.position().toPoint()
        self.grip = at.y() if event.button()==Qt.LeftButton and self.itemAt(at) else None
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        # Not passed on: the list would select every row the pointer crosses.
        if self.grip is None or not event.buttons() & Qt.LeftButton:
            return
        y = event.position().toPoint().y()
        if not self.moving:
            if abs(y-self.grip)<QApplication.startDragDistance():
                return
            row = self.row(self.itemAt(QPoint(5,self.grip)))
            if row>=0 and row!=self.currentRow():
                self.setCurrentRow(row)  # taken by its tick, which does not choose it
            self.moving = True
            self.viewport().setCursor(Qt.ClosedHandCursor)
        last = self.visualItemRect(self.item(self.count()-1))
        target = self.row(self.itemAt(QPoint(5,max(self.visualItemRect(self.item(0)).top()+1,min(last.bottom()-1,y)))))
        if target>=0 and target!=self.currentRow():
            self.carried.emit(self.currentRow(),target)

    def mouseReleaseEvent(self,event):
        moved, self.moving, self.grip = self.moving, False, None
        if moved:
            self.viewport().unsetCursor()
            self.setState(QListWidget.NoState)
            self.dropped.emit()
        else:
            super().mouseReleaseEvent(event)


class LayerPanel(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.index = 0
        self.mix = layers.Stack([])
        self.presets = {}
        self.start_history()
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
        self.saver = button(line,"Сохранить","Сохранить микс",self.save)
        button(line,"Открыть","Мои миксы",self.open_menu)
        line = row()
        line.addWidget(QLabel(tr("Слои")))
        line.addStretch()
        self.back = button(line,"\ue7a7","Отменить   Ctrl+Z",self.undo)
        self.forward = button(line,"\ue7a6","Повторить   Ctrl+Y",self.redo)
        for b in (self.back,self.forward):
            b.setObjectName("tool")
            b.setFixedSize(26,24)
        self.count = QLabel()
        self.count.setObjectName("sub")
        line.addWidget(self.count)
        self.list = LayerList()
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setStyleSheet("QListWidget::item {padding:5px 3px;}")
        self.list.carried.connect(self.carry)
        self.list.dropped.connect(self.changed)
        self.list.currentRowChanged.connect(self.choose)
        self.list.itemChanged.connect(self.visibility)
        box.addWidget(self.list,1)
        line = row()
        self.plus = button(line,"+","Добавить слой",self.add_menu)
        self.duplicate = button(line,"×2","Дублировать слой",lambda:self.insert(True))
        self.up = button(line,"↑","Выше",lambda:self.move(-1))
        self.down = button(line,"↓","Ниже",lambda:self.move(1))
        self.remove = button(line,"−","Удалить слой",self.delete)
        self.examples = QPushButton(tr("Готовые композиции")+"…")
        self.examples.setCursor(Qt.PointingHandCursor)
        self.examples.setFocusPolicy(Qt.NoFocus)
        self.examples.clicked.connect(lambda: self.gallery())
        box.addWidget(self.examples)
        self.effect = combo("Эффект")
        self.effect.activated.connect(self.replace)
        self.zone = combo("Клавиши")
        self.zone.activated.connect(self.select_zone)
        self.blend = combo("Наложение")
        self.blend.activated.connect(lambda i:self.change("blend",i))
        line = row()
        opaque = QLabel(tr("Непрозрачность"))
        line.addWidget(opaque)
        line.addStretch()
        self.pct = QLabel()
        line.addWidget(self.pct)
        self.opacity = SmoothSlider()
        self.opacity.setRange(0,100)
        self.opacity.setAccessibleName(tr("Непрозрачность"))
        self.opacity.valueChanged.connect(self.set_opacity)
        box.addWidget(self.opacity)
        line = row()
        self.keeper = button(line,"Записать в клавиатуру","Микс играет без программы, по кабелю и через донгл",self.keep)
        # About the chosen layer: nothing of it is there while the mix is empty.
        self.about = (self.effect,self.zone,self.blend,opaque,self.pct,self.opacity)
        self.retranslate()

    @property
    def item(self):
        """The chosen layer, None while there are no layers."""
        return self.mix.items[self.index] if self.mix.items else None

    def restore(self, cfg):
        stack = layers.checked(cfg.get("stack"))
        if not cfg.get("blank") and stack==layers.demo():
            stack = []  # an older version put it there, not the user
        self.mix = layers.Stack(stack)
        saved = cfg.get("mixes",{})
        self.presets = {n:items for n,data in list(saved.items())[:32]
                        if isinstance(n,str) and 0<len(n)<=40 and (items:=layers.checked(data))
                        } if isinstance(saved,dict) else {}
        self.index = 0
        self.start_history()
        self.rebuild()

    # -- undo -------------------------------------------------------------------
    def start_history(self):
        self.past, self.future = [], []
        self.mark = deepcopy(self.mix.items)

    def note(self):
        """Called once the hand rests, so dragging a slider makes one step."""
        if self.mix.items != self.mark:
            self.past = [*self.past[-49:],self.mark]
            self.future.clear()
            self.mark = deepcopy(self.mix.items)
            self.arrows()

    def undo(self):
        self.note()
        if self.past:
            self.future.append(self.mark)
            self.put(self.past.pop())

    def redo(self):
        self.note()
        if self.future:
            self.past.append(self.mark)
            self.put(self.future.pop())

    def put(self,items):
        """Layers that stay keep their object, so their animation runs on."""
        self.mark = deepcopy(items)
        chosen = self.item
        spare = list(self.mix.items)
        out = [None]*len(items)
        for fits in (lambda a,b:a==b, lambda a,b:a["effect"]==b["effect"]):
            for n,item in enumerate(items):
                old = next((o for o in spare if fits(o,item)),None) if out[n] is None else None
                if old is not None:
                    spare = [o for o in spare if o is not old]
                    old.clear()
                    old.update(deepcopy(item))
                    out[n] = old
        self.mix.items = [o if o is not None else deepcopy(i) for o,i in zip(out,items)]
        self.index = next((n for n,o in enumerate(self.mix.items) if o is chosen),max(0,min(self.index,len(items)-1)))
        self.changed()

    def arrows(self):
        self.back.setEnabled(bool(self.past) or self.mix.items!=self.mark)
        self.forward.setEnabled(bool(self.future))

    def carry(self,start,end):
        """A layer is being dragged: it is in its new place at once, also on the keyboard."""
        items = self.mix.items
        items.insert(end,items.pop(start))
        self.index = end
        with QSignalBlocker(self.list):
            self.list.insertItem(end,self.list.takeItem(start))
            self.list.setCurrentRow(end)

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

    def barred(self,effect):
        """Is it one the firmware in the keyboard does not know yet?"""
        return self.owner.old and effect in onboard.V10

    def bar_effects(self):
        for n in range(self.effect.count()):
            barred = self.barred(self.effect.itemData(n))
            item = self.effect.model().item(n)
            item.setEnabled(not barred)
            item.setToolTip(tr("Нужна прошивка V10. Она есть в настройках.") if barred else "")

    def rebuild(self):
        with QSignalBlocker(self.list):
            self.list.clear()
            for item in self.mix.items:
                title = tr(layers.CATALOG[item["effect"]].name)
                row = QListWidgetItem(title)
                row.setSizeHint(QSize(150,30))
                row.setToolTip(title+"\n"+tr("Перетащи слой, чтобы поменять порядок"))
                row.setCheckState(Qt.Checked if item["enabled"] else Qt.Unchecked)
                self.list.addItem(row)
            self.list.setCurrentRow(self.index)
        self.sync()

    def dim(self):
        """A layer that shows nothing is grey, and says why."""
        with QSignalBlocker(self.list):
            for n,item in enumerate(self.mix.items):
                row = self.list.item(n)
                if row is None:
                    return
                seen = item["enabled"] and item["opacity"] and item["keys"]
                row.setData(Qt.ForegroundRole,None if seen else theme.color("unseen"))
                title = tr(layers.CATALOG[item["effect"]].name)
                row.setText(title if item["keys"] else title+" · 0")
                row.setToolTip(title+"\n"+tr("Перетащи слой, чтобы поменять порядок" if item["keys"]
                                             else "Слой не виден: выбери ему клавиши"))

    def sync(self):
        n = len(self.mix.items)
        self.count.setText(f"{n} / {layers.LIMIT}")
        self.arrows()
        self.dim()
        self.up.setEnabled(self.index>0)
        self.down.setEnabled(self.index<n-1)
        self.remove.setEnabled(n>0)
        self.plus.setEnabled(n<layers.LIMIT)
        self.duplicate.setEnabled(0<n<layers.LIMIT)
        for b in (self.saver,self.keeper):
            b.setEnabled(n>0)
        self.examples.setText(tr("Готовые композиции")+"…")
        self.examples.setVisible(not n)
        kind = "" if n else "tonal"  # the one thing to do on an empty page
        if self.plus.objectName()!=kind:
            self.plus.setObjectName(kind)
            self.plus.style().unpolish(self.plus)
            self.plus.style().polish(self.plus)
        if not n:
            for view in self.about:
                view.hide()
            return
        self.effect.setCurrentIndex(self.effect.findData(self.item["effect"]))
        self.blend.setCurrentIndex(self.item["blend"])
        self.update_zone()
        with QSignalBlocker(self.opacity):
            self.opacity.setValue(self.item["opacity"])
        self.pct.setText(f'{self.item["opacity"]}%')
        for view in self.about:  # last: they appear with their values
            view.show()

    def update_zone(self):
        if not self.item:
            if hasattr(self.owner,"board"):
                self.owner.board.select(set())
            return
        keys = set(self.item["keys"])
        name = next((name for name,ids in GROUPS.items() if ids==keys),"Свои клавиши")
        self.zone.setItemText(5,tr("Свои клавиши")+f" ({len(keys)})")
        self.zone.setCurrentIndex(self.zone.findData(name))
        if hasattr(self.owner,"board") and self.owner.pc_kind()==-1:
            self.owner.board.select(keys if len(keys)<81 else set())
        self.zone.setToolTip(tr("Клик по клавише меняет выделение"))

    def select_zone(self, i):
        # "Own keys" has nothing to choose: they are clicked on the board.
        self.set_keys(GROUPS.get(self.zone.itemData(i),self.item["keys"]))

    def set_keys(self, keys):
        self.item["keys"] = sorted(keys)
        self.update_zone()
        self.dim()
        self.owner.save_timer.start()

    adding = None  # what the held button does to further keys: True adds, False removes

    def key(self, k):
        """The first click on a full board starts a zone of its own, and giving
        up its last key fills the board again. A layer is never left without keys."""
        if not self.item:
            return
        keys = set(self.item["keys"])
        if len(keys)==81:
            keys.clear()
        self.adding = k not in keys
        keys ^= {k}
        if not keys:
            self.adding, keys = None, GROUPS["Все"]
        self.set_keys(keys)

    def sweep(self, k):
        if not self.item:
            return
        keys = set(self.item["keys"])
        if self.adding is None or (k in keys)==self.adding or (not self.adding and keys=={k}):
            return
        self.set_keys(keys ^ {k})

    def visibility(self, row):
        self.mix.items[self.list.row(row)]["enabled"] = row.checkState()==Qt.Checked
        self.dim()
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
        self.dim()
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

    def add_menu(self):
        """Which effect the new layer gets."""
        menu = QMenu(self)
        menu.addAction(tr("Сплошной цвет"),lambda: self.insert(False,"solid"))
        for group in fx.GROUPS:
            part = menu.addMenu(tr(group))
            for effect in fx.EFFECTS:
                if effect.group==group:
                    part.addAction(tr(effect.name),lambda checked=False,key=effect.id:self.insert(False,key)
                                   ).setEnabled(not self.barred(effect.id))
        menu.exec(self.plus.mapToGlobal(self.plus.rect().topLeft()))
        menu.deleteLater()

    def insert(self,duplicate,effect="stars"):
        if len(self.mix.items)<layers.LIMIT:
            # The first one has nothing below it to shine through.
            item = deepcopy(self.item) if duplicate else layers.layer(effect,75 if self.item else 100)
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
        if self.mix.items:
            self.mix.items.pop(self.index)
            self.index = max(0,min(self.index,len(self.mix.items)-1))
            self.changed()

    def save(self):
        if not self.mix.items:  # Ctrl+S comes here as well
            return self.owner.host.notify("Слоёв пока нет. Нажми «+» слева.")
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
            host.slots.deleteLater()  # its parent would keep it for good
            host.slots = None
            return
        blob = self.packed()
        if blob is not None:
            host.keep_mix(blob)

    def packed(self):
        """The mix for the keyboard, None when there is nothing to store."""
        host = self.owner.host
        items = self.mix.items
        if self.owner.old and onboard.needs([i for i in items if i["effect"] not in onboard.FED])>=10:
            QMessageBox.information(self,tr("Записать в клавиатуру"),tr("Нужна прошивка V10. Она есть в настройках."))
            return None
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
        menu.addAction(tr("Готовые композиции")+"…",self.gallery)
        menu.addSeparator()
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
        menu.deleteLater()

    def gallery(self):
        from ready import Gallery
        window = Gallery(self.owner.host,self.show_items)
        window.exec()
        window.deleteLater()

    def discard(self,name):
        if QMessageBox.question(self,tr("Мои миксы"),tr("Удалить")+"?",
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            del self.presets[name]
            self.owner.host.persist()

    def load(self,name):
        self.mix = layers.Stack(deepcopy(self.presets[name]))
        self.index = 0
        self.changed()

