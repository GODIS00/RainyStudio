// Made by tools/effects.py from the Python version, do not edit.
use crate::fx::{Effect, Kind, Param};

pub const GROUPS: [&str; 5] = ["С ПК · ПЕРЕЛИВЫ", "С ПК · ЖИВЫЕ", "С ПК · НА НАЖАТИЯ", "С ПК · МУЗЫКА", "С ПК · СИСТЕМА"];

pub const PALETTES: [(&str, &[[u8; 3]]); 14] = [
("Закат", &[[255, 94, 58], [255, 42, 104], [138, 43, 226]]),
("Океан", &[[0, 198, 255], [0, 114, 255], [0, 255, 213]]),
("Неон", &[[255, 0, 230], [0, 240, 255], [255, 251, 0]]),
("Лава", &[[255, 34, 0], [255, 136, 0], [255, 208, 0]]),
("Лес", &[[0, 255, 135], [11, 171, 100], [96, 239, 255]]),
("Синтвейв", &[[255, 43, 214], [123, 47, 255], [0, 229, 255]]),
("Лёд", &[[255, 255, 255], [159, 231, 255], [74, 168, 255]]),
("Конфеты", &[[255, 154, 213], [195, 166, 255], [154, 230, 255]]),
("Матрица", &[[0, 255, 65], [212, 255, 212]]),
("Огонь", &[[255, 0, 0], [255, 106, 0], [255, 200, 0], [255, 243, 176]]),
("Светофор", &[[46, 230, 166], [255, 210, 63], [255, 45, 74]]),
("Полиция", &[[255, 0, 48], [0, 80, 255]]),
("Мята", &[[77, 255, 184], [31, 209, 160], [23, 168, 232]]),
("Белый", &[[255, 255, 255]]),
];

/// Effects of the keyboard itself, by their number, and whether they answer key presses
pub const STOCK: [(&str, bool); 19] = [
("Выключено", false),
("Волна", false),
("Вихрь", false),
("Потоки", false),
("Перелив", false),
("Дыхание", false),
("Импульс", false),
("Затухание", true),
("Рябь", true),
("Лазер", true),
("Звёзды", false),
("Мозаика", false),
("Каскад", false),
("Крылья", false),
("Метеор", false),
("Дождь", false),
("Сканер", false),
("Отклик", true),
("Орбита", false),
];

/// Ready colourings: a name and 81 colours
pub const PRESETS: [(&str, &str); 8] = [
("Северное сияние", "4affbb43ebcb3fded53ad0df35c3ea2fb2f72ea4ff3595fe3d86fe4673fd4e64fd5555fc5d47fc7b59fd9266fd47f5c342e8cd3ddad839cde234c0ed30b2f72ea5ff3596fe3c87fe4478fe4b69fd525afd5a4cfc7857fda470fd43eacc3dd9d938cce334beee2fb1f82ea3ff3694fe3d85fe4477fd4c68fd5359fd5a4afc6f51fc8c62fdb278fe3fe0d339cee234c0ec30b3f62da5ff3597fe3c88fe4379fe4b6afd525bfd594cfc6b4ffc9165fdc080fe3bd5dc34bfed2fb2f72ea4ff3595fe3d86fe4477fd4b68fd535afd5a4bfc6d51fc8d63fdb378fe3bd3dd35c3ea2fb2f7427bfe5e48fc7555fdaa73fec180fed88dfe"),
("Закат", "ffc857ffae4fff9c4aff8a44ff793fff6238fe5337fc4e42f9484ef6415cf43b68f13573ee307fda3198ca32abffbb53ffa94eff9748ff8643ff743dff6338fe5437fc4e42fa484df74359f53d64f2376ff0327bdc3195be32b9ffac4eff9648ff8442ff723dff6138fe5338fc4d43f9484ef7425af43c65f23770f0317ce2318dce32a5b433c5ff9f4aff8743ff753eff6338ff5436fc4e41fa494df74358f53d63f2386ff0327ae5308acb32a9ab33d0ff9046ff733dff6238fe5337fc4e42f9484ef74259f53d64f23770f0317be3318ccd32a7b333c6ff8e45ff783fff6238f84456ed3080de3193ba33beaa33d19a34e4"),
("Лагуна", "0860ff0775ff0682ff0590ff049eff03afff02bdff02cbff01d8ff01e6fc06e8f30aeaea0eebe114edd519efcc076aff0778ff0686ff0593ff04a1ff03afff02bcff02caff01d8ff00e5ff04e7f609e9ed0debe414edd61cf0c50776ff0687ff0595ff04a2ff03b0ff02beff02ccff01d9ff00e6fe05e8f509e9ec0debe312ecda17eece1ff1bf0680ff0593ff04a0ff03aeff03bcff02c9ff01d7ff00e5ff04e7f708e9ed0deae411ecdb18eecc21f2ba058cff04a2ff03afff02bdff02cbff01d8ff00e6ff04e8f609e9ed0debe312ecda18eece1ff1bf058dff049eff03afff00e2ff0febe013edd71df0c221f2b926f3b0"),
("Сакура", "ff6081ff6e8dff7795ff809dff89a5ff95afff9eb7ffa7bfffb0c7fdb7d0f4b1d5ecacdae4a6dfd99ee6d198eaff6787ff708fff7997ff829fff8ba7ff94afff9db7ffa6bfffb0c7ffb9cff7b3d4efaed9e7a8deda9fe5ca94eeff6f8eff7a98ff83a0ff8ca8ff95b0ff9eb8ffa7c0ffb0c8feb9cff6b3d4eeadd9e6a7dedda1e3d39ae9c591f1ff7594ff829fff8ba7ff94aeff9db6ffa6beffafc6ffb8cef7b4d3efaed8e7a8dddfa2e2d199eac08df4ff7d9aff8ca7ff95afff9eb7ffa7bfffb0c7ffb9cff7b3d4eeadd9e6a7dedea2e3d29ae9c590f1ff7e9bff89a5ff95afffb7cde3a5dfdba0e4c893efc08df4b887f9"),
("Аркада", "ff91bfa89affa89affa89affa89affa89affa89affa89affa89affa89affa89affa89affa89affa89affa89aff657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee68e8ef657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee68e8ef68e8ef68e8ef657fee657fee657fee657fee657fee657fee657fee657feeff91bf657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee657fee68e8ef657fee657fee657fee657fee657fee657fee68e8ef68e8ef68e8ef"),
("Спектр", "ff405fff6e4eff8d43ffab38f8c335e7da3adaec3dcefe41a0fb6362f69233f2b518e4d125c5de369cef437dfbff5756ff764bff9540ffb335f4c736e8d93adbeb3dcefe41a1fb6272f78643f3a914efcd21d0da35a0ed566fffff714dff983fffb634f3c936e6db3ad9ed3eccff429dfb666ef7893ef3ad15ecce22ccdb2fade84086f86a68ffff8845ffb235f5c636e8d839dbeb3dcffd41a4fb6075f78445f3a816efcb20d1d92db2e6437ffb7d61ffffa23bf4c836e7da3adaec3dcdfe419ffb6470f78741f3ab15edce22ceda2fafe74183f96b67ffffa53af7c335e7da3a7df87e26c3df33a4ec5f6cff7f61ff9f55ff"),
("Лёд", "ccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedffccedff"),
("Тишина", "000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000"),
];

pub const EFFECTS: [Effect; 48] = [
Effect { id: "gradient", number: 1, name: "Свой градиент", group: 0, about: "Твои цвета плывут полосами, волнами, кругами или мерцают.", palette: &[[0, 198, 255], [123, 47, 255], [255, 43, 214]], sharp: false, reactive: false, params: &[
Param { key: "pattern", label: "Рисунок", start: 0, kind: Kind::Choice(&["Полосы", "Волна", "Круги", "Перелив", "Мерцание", "Статично"]) },
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "angle", label: "Направление", start: 0, kind: Kind::Slider(0, 359, "°") },
Param { key: "size", label: "Размер", start: 2, kind: Kind::Slider(1, 8, "") },
Param { key: "reverse", label: "В обратную сторону", start: 0, kind: Kind::Toggle },
] },
Effect { id: "rainbow", number: 4, name: "Радуга", group: 0, about: "Все цвета радуги: полосами, кругами, вихрем или всей клавиатурой сразу.", palette: &[], sharp: false, reactive: false, params: &[
Param { key: "style", label: "Рисунок", start: 0, kind: Kind::Choice(&["Полосы", "Круги", "Вихрь", "Вся сразу"]) },
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "angle", label: "Направление", start: 0, kind: Kind::Slider(0, 359, "°") },
Param { key: "size", label: "Размер", start: 3, kind: Kind::Slider(1, 10, "") },
Param { key: "sat", label: "Насыщенность", start: 100, kind: Kind::Slider(20, 100, "%") },
Param { key: "reverse", label: "В обратную сторону", start: 0, kind: Kind::Toggle },
] },
Effect { id: "breath", number: 5, name: "Дыхание раскраски", group: 0, about: "Твоя раскраска со вкладки «Раскраска» плавно дышит или бьётся, как сердце.", palette: &[], sharp: false, reactive: false, params: &[
Param { key: "shape", label: "Ритм", start: 0, kind: Kind::Choice(&["Плавно", "Сердцебиение", "Мигание"]) },
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "depth", label: "Глубина", start: 75, kind: Kind::Slider(10, 100, "%") },
] },
Effect { id: "aurora", number: 6, name: "Северное сияние", group: 0, about: "Переливающиеся ленты сияния бегут по клавиатуре.", palette: &[[0, 255, 157], [0, 195, 255], [106, 60, 255], [255, 60, 172]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "size", label: "Волнистость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "glow", label: "Ширина ленты", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "bg", label: "Фон", start: 6, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "plasma", number: 7, name: "Плазма", group: 0, about: "Классическая демосценовая плазма: цвета кипят и смешиваются.", palette: &[[255, 43, 214], [123, 47, 255], [0, 229, 255], [0, 255, 156]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "size", label: "Масштаб", start: 5, kind: Kind::Slider(1, 10, "") },
] },
Effect { id: "spiral", number: 8, name: "Спираль", group: 0, about: "Закрученные рукава цвета вращаются вокруг центра.", palette: &[[255, 138, 31], [255, 61, 127], [178, 60, 255], [61, 123, 255]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "arms", label: "Рукава", start: 2, kind: Kind::Slider(1, 6, "") },
Param { key: "twist", label: "Закрутка", start: 4, kind: Kind::Slider(0, 10, "") },
Param { key: "reverse", label: "Против часовой", start: 0, kind: Kind::Toggle },
] },
Effect { id: "radar", number: 9, name: "Радар", group: 0, about: "Луч радара обходит клавиатуру и подсвечивает цели.", palette: &[[0, 255, 156], [0, 224, 255]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "trail", label: "Шлейф", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "rings", label: "Сетка колец", start: 1, kind: Kind::Toggle },
Param { key: "targets", label: "Цели", start: 1, kind: Kind::Toggle },
] },
Effect { id: "scanner", number: 10, name: "Сканер", group: 0, about: "Полоса света мечется туда-обратно и оставляет шлейф.", palette: &[[255, 23, 68], [255, 122, 26]], sharp: false, reactive: false, params: &[
Param { key: "dir", label: "Направление", start: 0, kind: Kind::Choice(&["Горизонтально", "Вертикально"]) },
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "width", label: "Ширина", start: 3, kind: Kind::Slider(1, 10, "") },
Param { key: "trail", label: "Шлейф", start: 5, kind: Kind::Slider(0, 10, "") },
] },
Effect { id: "heart", number: 11, name: "Пульс", group: 0, about: "Сердцебиение: двойной удар расходится от центра.", palette: &[[255, 30, 86], [255, 122, 162]], sharp: false, reactive: false, params: &[
Param { key: "bpm", label: "Ударов в минуту", start: 72, kind: Kind::Slider(40, 180, "") },
Param { key: "wave", label: "Волной от центра", start: 1, kind: Kind::Toggle },
Param { key: "bg", label: "Фон", start: 8, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "police", number: 13, name: "Мигалка", group: 0, about: "Спецсигнал: двойные вспышки двух цветов.", palette: &[[255, 0, 48], [0, 80, 255]], sharp: true, reactive: false, params: &[
Param { key: "style", label: "Рисунок", start: 0, kind: Kind::Choice(&["Половинки", "Ряды", "По кругу"]) },
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
] },
Effect { id: "strobe", number: 12, name: "Стробоскоп", group: 0, about: "Вспышки всей клавиатурой. Осторожно: яркое мигание.", palette: &[[255, 255, 255]], sharp: true, reactive: false, params: &[
Param { key: "hz", label: "Частота", start: 4, kind: Kind::Slider(1, 15, " Гц") },
Param { key: "duty", label: "Длина вспышки", start: 20, kind: Kind::Slider(5, 60, "%") },
Param { key: "cycle", label: "Цвета по кругу", start: 0, kind: Kind::Toggle },
] },
Effect { id: "fire", number: 14, name: "Огонь", group: 1, about: "Языки пламени поднимаются от пробела вверх.", palette: &[[255, 0, 0], [255, 106, 0], [255, 200, 0], [255, 243, 176]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "height", label: "Высота", start: 5, kind: Kind::Slider(1, 10, "") },
] },
Effect { id: "matrix", number: 15, name: "Матрица", group: 1, about: "Цифровой дождь: светлые капли падают столбцами и тянут хвост.", palette: &[[0, 255, 65], [212, 255, 212]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "density", label: "Плотность", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "trail", label: "Шлейф", start: 5, kind: Kind::Slider(1, 10, "") },
] },
Effect { id: "ripples", number: 16, name: "Капли", group: 1, about: "Капли падают на клавиатуру, и от каждой расходятся круги.", palette: &[[0, 198, 255], [0, 114, 255], [0, 255, 213]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "density", label: "Плотность", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "size", label: "Размер кругов", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "bg", label: "Фон", start: 4, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "stars", number: 17, name: "Звёздное небо", group: 1, about: "Звёзды тихо загораются и гаснут на тёмном небе.", palette: &[[255, 255, 255], [159, 231, 255], [195, 166, 255]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "density", label: "Плотность", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "bg", label: "Фон", start: 6, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "confetti", number: 18, name: "Конфетти", group: 1, about: "Клавиши вспыхивают случайными цветами и тают.", palette: &[[255, 154, 213], [195, 166, 255], [154, 230, 255], [255, 224, 138]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "density", label: "Плотность", start: 6, kind: Kind::Slider(1, 10, "") },
Param { key: "rainbow", label: "Все цвета радуги", start: 0, kind: Kind::Toggle },
] },
Effect { id: "comets", number: 19, name: "Кометы", group: 1, about: "Кометы пролетают через клавиатуру и тянут за собой хвост.", palette: &[[255, 255, 255], [0, 229, 255], [123, 47, 255]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "density", label: "Плотность", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "angle", label: "Направление", start: 20, kind: Kind::Slider(0, 359, "°") },
Param { key: "trail", label: "Шлейф", start: 5, kind: Kind::Slider(1, 10, "") },
] },
Effect { id: "fireworks", number: 20, name: "Фейерверк", group: 1, about: "Ракеты взлетают и рассыпаются искрами.", palette: &[[255, 61, 127], [255, 210, 63], [61, 123, 255], [46, 230, 166]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "density", label: "Плотность", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "trail", label: "Шлейф", start: 4, kind: Kind::Slider(1, 10, "") },
] },
Effect { id: "lava", number: 21, name: "Лава-лампа", group: 1, about: "Мягкие капли лавы медленно плавают и сливаются.", palette: &[[255, 34, 0], [255, 136, 0], [255, 208, 0]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 3, kind: Kind::Slider(1, 10, "") },
Param { key: "count", label: "Капель", start: 4, kind: Kind::Slider(2, 8, "") },
Param { key: "size", label: "Размер", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "bg", label: "Фон", start: 10, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "snake", number: 23, name: "Змейка", group: 1, about: "Змейка сама ползает по клавишам, ест еду и растёт.", palette: &[[0, 255, 156], [0, 179, 255]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "food", label: "Цвет еды", start: 0, kind: Kind::Choice(&["Красная", "Жёлтая", "Белая"]) },
] },
Effect { id: "life", number: 24, name: "Игра «Жизнь»", group: 1, about: "Клеточный автомат Конвея: клетки рождаются и умирают по правилам.", palette: &[[0, 229, 255], [123, 47, 255], [255, 43, 214]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "density", label: "Плотность", start: 4, kind: Kind::Slider(1, 10, "") },
] },
Effect { id: "glitch", number: 25, name: "Глитч", group: 1, about: "Цифровые помехи: блоки клавиш дёргаются и меняют цвет.", palette: &[[0, 240, 255], [255, 0, 230], [255, 251, 0]], sharp: true, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 6, kind: Kind::Slider(1, 10, "") },
Param { key: "power", label: "Сила помех", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "bg", label: "Фон", start: 12, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "splash", number: 27, name: "Всплеск", group: 2, about: "От каждой нажатой клавиши расходится цветная волна.", palette: &[[255, 138, 31], [255, 61, 127], [178, 60, 255]], sharp: false, reactive: true, params: &[
Param { key: "mode", label: "Цвет", start: 0, kind: Kind::Choice(&["Палитра по кругу", "Случайный", "Радуга", "По месту"]) },
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "size", label: "Размер волны", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "bg", label: "Фон", start: 0, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "trail", number: 28, name: "След", group: 2, about: "Нажатая клавиша вспыхивает и медленно гаснет.", palette: &[[0, 229, 255], [123, 47, 255], [255, 43, 214]], sharp: false, reactive: true, params: &[
Param { key: "mode", label: "Цвет", start: 0, kind: Kind::Choice(&["Палитра по кругу", "Случайный", "Радуга", "По месту"]) },
Param { key: "fade", label: "Время затухания", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "bg", label: "Фон", start: 0, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "cross", number: 29, name: "Крест", group: 2, about: "От нажатой клавиши разбегаются лучи по ряду и по столбцу.", palette: &[[46, 230, 166], [0, 229, 255], [255, 210, 63]], sharp: false, reactive: true, params: &[
Param { key: "mode", label: "Цвет", start: 0, kind: Kind::Choice(&["Палитра по кругу", "Случайный", "Радуга", "По месту"]) },
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "bg", label: "Фон", start: 0, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "heatmap", number: 30, name: "Тепловая карта", group: 2, about: "Чем чаще жмёшь клавишу, тем горячее её цвет.", palette: &[[0, 24, 255], [0, 229, 255], [46, 230, 166], [255, 210, 63], [255, 45, 74]], sharp: false, reactive: true, params: &[
Param { key: "memory", label: "Память", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "cold", label: "Подсвечивать нетронутые", start: 1, kind: Kind::Toggle },
] },
Effect { id: "typing", number: 31, name: "Радужный набор", group: 2, about: "Каждое нажатие сдвигает радугу, а нажатая клавиша вспыхивает белым.", palette: &[], sharp: false, reactive: true, params: &[
Param { key: "size", label: "Размер", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "flash", label: "Вспышка", start: 1, kind: Kind::Toggle },
Param { key: "sat", label: "Насыщенность", start: 100, kind: Kind::Slider(20, 100, "%") },
] },
Effect { id: "equalizer", number: 32, name: "Эквалайзер", group: 3, about: "Столбики спектра звука, который сейчас играет на ПК.", palette: &[[46, 230, 166], [255, 210, 63], [255, 45, 74]], sharp: false, reactive: false, params: &[
Param { key: "style", label: "Вид", start: 0, kind: Kind::Choice(&["Снизу", "Из центра", "Цвет по частоте"]) },
Param { key: "gain", label: "Чувствительность", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "peaks", label: "Пики", start: 1, kind: Kind::Toggle },
Param { key: "bg", label: "Фон", start: 0, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "bass", number: 33, name: "Басы", group: 3, about: "Вся клавиатура бьётся в такт басам и меняет цвет на ударах.", palette: &[[255, 43, 214], [123, 47, 255], [0, 229, 255], [255, 138, 31]], sharp: false, reactive: false, params: &[
Param { key: "gain", label: "Чувствительность", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "wave", label: "Волна от центра", start: 1, kind: Kind::Toggle },
Param { key: "bg", label: "Фон", start: 6, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "loudness", number: 34, name: "Бегущая громкость", group: 3, about: "Громкость звука бежит по клавиатуре столбиками справа налево.", palette: &[[0, 229, 255], [123, 47, 255], [255, 43, 214]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "gain", label: "Чувствительность", start: 5, kind: Kind::Slider(1, 10, "") },
] },
Effect { id: "load", number: 35, name: "Нагрузка ПК", group: 4, about: "Ряд F показывает загрузку процессора, цифровой ряд — занятую память.", palette: &[[46, 230, 166], [255, 210, 63], [255, 45, 74]], sharp: false, reactive: false, params: &[
Param { key: "style", label: "Вид", start: 0, kind: Kind::Choice(&["Полоски", "Заливка процессором"]) },
Param { key: "bg", label: "Фон", start: 8, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "helix", number: 2, name: "Двойная спираль", group: 0, about: "Две световые нити переплетаются и меняются цветами на поворотах.", palette: &[[0, 255, 208], [54, 138, 255], [255, 48, 140], [255, 173, 84]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "size", label: "Толщина", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "turns", label: "Витки", start: 2, kind: Kind::Slider(1, 4, "") },
Param { key: "reverse", label: "В обратную сторону", start: 0, kind: Kind::Toggle },
] },
Effect { id: "shallows", number: 3, name: "Блики воды", group: 0, about: "Тонкие полосы света пересекаются и вспыхивают, как на дне бассейна.", palette: &[[3, 16, 76], [0, 102, 202], [0, 234, 202], [223, 255, 255]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "size", label: "Масштаб", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "light", label: "Блики", start: 6, kind: Kind::Slider(1, 10, "") },
] },
Effect { id: "bounce", number: 22, name: "Прыгучие огни", group: 1, about: "Цветные огни скачут по клавишам. При каждом отскоке вспыхивает нижний ряд.", palette: &[[255, 65, 92], [255, 203, 53], [55, 255, 198], [157, 99, 255]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "count", label: "Огни", start: 4, kind: Kind::Slider(1, 8, "") },
Param { key: "size", label: "Свечение", start: 5, kind: Kind::Slider(1, 10, "") },
] },
Effect { id: "split_beam", number: 26, name: "Разряд", group: 2, about: "От нажатой клавиши в обе стороны бегут два луча с цветным шлейфом.", palette: &[[239, 255, 255], [35, 235, 255], [114, 67, 255], [251, 21, 138]], sharp: false, reactive: true, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "trail", label: "Шлейф", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "bg", label: "Фон", start: 3, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "garland", number: 36, name: "Гирлянда", group: 1, about: "Новогодние лампочки бегут, переливаются или мигают через одну.", palette: &[[255, 32, 32], [255, 176, 0], [32, 224, 64], [32, 112, 255], [255, 48, 192]], sharp: false, reactive: false, params: &[
Param { key: "pattern", label: "Рисунок", start: 0, kind: Kind::Choice(&["Бегущие огни", "Переливы", "Через одну", "По цветам"]) },
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "gap", label: "Шаг лампочек", start: 1, kind: Kind::Slider(1, 4, "") },
Param { key: "bg", label: "Фон", start: 8, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "city", number: 37, name: "Ночной город", group: 1, about: "Клавиши как окна: загораются и гаснут, а по нижнему ряду едут машины.", palette: &[[255, 179, 71], [255, 224, 160], [127, 184, 255]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "lit", label: "Окна", start: 6, kind: Kind::Slider(1, 10, "") },
Param { key: "cars", label: "Машины", start: 5, kind: Kind::Slider(0, 10, "") },
Param { key: "bg", label: "Фон", start: 5, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "hyperjump", number: 38, name: "Гиперпрыжок", group: 1, about: "Звёзды летят из центра навстречу и вытягиваются в полосы.", palette: &[[255, 255, 255], [159, 216, 255], [125, 123, 255]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "density", label: "Плотность", start: 6, kind: Kind::Slider(1, 10, "") },
Param { key: "trail", label: "Шлейф", start: 5, kind: Kind::Slider(1, 10, "") },
] },
Effect { id: "stained_glass", number: 39, name: "Витраж", group: 0, about: "Цветные стёкла медленно двигаются и меняют форму.", palette: &[[255, 30, 60], [255, 180, 0], [0, 180, 90], [0, 100, 255], [160, 30, 255]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "count", label: "Стёкла", start: 7, kind: Kind::Slider(3, 12, "") },
Param { key: "edge", label: "Контур", start: 4, kind: Kind::Slider(0, 10, "") },
] },
Effect { id: "ink", number: 40, name: "Чернила в воде", group: 1, about: "Капли цвета расплываются, закручиваются и смешиваются.", palette: &[[43, 92, 255], [255, 43, 138], [138, 43, 255], [0, 200, 200]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "density", label: "Плотность", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "size", label: "Размер капель", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "bg", label: "Фон", start: 4, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "pendulums", number: 41, name: "Маятники", group: 0, about: "Столбцы качаются с разной скоростью: то складываются в узор, то рассыпаются.", palette: &[[0, 229, 255], [123, 47, 255], [255, 43, 214], [255, 176, 58]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "size", label: "Толщина", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "trail", label: "Шлейф", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "spread", label: "Разбег", start: 5, kind: Kind::Slider(1, 10, "") },
] },
Effect { id: "fireflies", number: 42, name: "Светлячки", group: 1, about: "Тёплые огоньки плавают в темноте и время от времени мигают вместе.", palette: &[[216, 255, 60], [255, 210, 60], [125, 255, 106]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "count", label: "Светлячки", start: 9, kind: Kind::Slider(2, 16, "") },
Param { key: "size", label: "Свечение", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "bg", label: "Фон", start: 2, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "muncher", number: 43, name: "Обжора", group: 1, about: "Обжора ест точки по рядам, за ним гонятся призраки. В конце он гонится за ними.", palette: &[[255, 230, 0], [255, 185, 160]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "ghosts", label: "Призраки", start: 3, kind: Kind::Slider(0, 4, "") },
Param { key: "dots", label: "Яркость точек", start: 12, kind: Kind::Slider(2, 40, "%") },
] },
Effect { id: "gravity", number: 44, name: "Притяжение", group: 2, about: "Огоньки слетаются к нажатой клавише и кружат вокруг неё.", palette: &[[0, 229, 255], [123, 47, 255], [255, 43, 214], [255, 210, 63]], sharp: false, reactive: true, params: &[
Param { key: "speed", label: "Скорость", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "count", label: "Огни", start: 10, kind: Kind::Slider(3, 20, "") },
Param { key: "hold", label: "Время притяжения", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "size", label: "Свечение", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "bg", label: "Фон", start: 0, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "lightshow", number: 45, name: "Цветомузыка", group: 3, about: "Вспышки под музыку: басы, середина и верха своими цветами.", palette: &[[255, 32, 64], [32, 255, 128], [48, 96, 255]], sharp: false, reactive: false, params: &[
Param { key: "gain", label: "Чувствительность", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "size", label: "Размер вспышек", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "fade", label: "Время затухания", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "bg", label: "Фон", start: 5, kind: Kind::Slider(0, 30, "%") },
] },
Effect { id: "black_hole", number: 46, name: "Чёрная дыра", group: 1, about: "Свет закручивается вокруг тёмного центра и падает в него.", palette: &[[255, 243, 200], [255, 154, 31], [255, 43, 94], [90, 30, 255]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "size", label: "Размер дыры", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "arms", label: "Рукава", start: 2, kind: Kind::Slider(1, 5, "") },
Param { key: "matter", label: "Вещество", start: 5, kind: Kind::Slider(0, 10, "") },
] },
Effect { id: "kaleidoscope", number: 47, name: "Калейдоскоп", group: 0, about: "Симметричные узоры из твоих цветов складываются и рассыпаются.", palette: &[[255, 43, 106], [255, 210, 63], [25, 227, 194], [90, 60, 255]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "rays", label: "Лучи", start: 4, kind: Kind::Slider(2, 8, "") },
Param { key: "size", label: "Масштаб", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "spin", label: "Вращение", start: 1, kind: Kind::Toggle },
] },
Effect { id: "snowfall", number: 48, name: "Снегопад", group: 1, about: "Хлопья падают и кружатся, внизу растут сугробы и понемногу тают.", palette: &[[255, 255, 255], [168, 212, 255], [26, 60, 255]], sharp: false, reactive: false, params: &[
Param { key: "speed", label: "Скорость", start: 4, kind: Kind::Slider(1, 10, "") },
Param { key: "density", label: "Плотность", start: 5, kind: Kind::Slider(1, 10, "") },
Param { key: "pile", label: "Сугробы", start: 5, kind: Kind::Slider(0, 10, "") },
Param { key: "wind", label: "Ветер", start: 2, kind: Kind::Slider(0, 10, "") },
Param { key: "bg", label: "Фон", start: 6, kind: Kind::Slider(0, 30, "%") },
] },
];

/// One colour, for the layers of the constructor only
pub const SOLID: Effect =
Effect { id: "solid", number: 0, name: "Сплошной цвет", group: 0, about: "Сплошной цвет", palette: &[[134, 82, 255]], sharp: false, reactive: false, params: &[
] };

/// The LED at every place of the key matrix, 16 to a row. 255: none
pub const MATRIX: [u8; 96] = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 255, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 255, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 255, 255, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 255, 57, 44, 58, 59, 255, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 255, 70, 71, 255, 72, 73, 74, 255, 255, 255, 255, 255, 75, 255, 76, 77, 255, 78, 79, 80];

/// Ready mixes for the constructor, as they stand in a file
pub const MIXES: [(&str, &str); 15] = [
("Сияние и звёзды", r##"[{"effect":"trail","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ffffff"],"fade":5}},{"effect":"stars","opacity":85,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"speed":4,"density":4,"bg":0}},{"effect":"aurora","opacity":100,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"speed":4,"size":6,"glow":6}}]"##),
("Океан и дождь", r##"[{"effect":"splash","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#dfffff","#5ad7ff"],"size":4}},{"effect":"ripples","opacity":80,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"speed":5,"density":5,"bg":0}},{"effect":"shallows","opacity":100,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"speed":3,"size":6,"light":6}}]"##),
("Костёр", r##"[{"effect":"trail","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#fff3b0","#ffc800"],"fade":6}},{"effect":"confetti","opacity":70,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ffb84d","#ff6a00"],"speed":6,"density":2}},{"effect":"fire","opacity":100,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"speed":5,"height":6}}]"##),
("Ночной город", r##"[{"effect":"trail","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ffd23f","#ff8a1f"],"fade":6}},{"effect":"comets","opacity":90,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ffffff","#ffb84d","#ff3d7f"],"speed":6,"density":3,"angle":0,"trail":6}},{"effect":"gradient","opacity":65,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#0a1a6b","#3b1a8f","#0b4f8a"],"pattern":1,"speed":2,"size":3}}]"##),
("Киберпанк", r##"[{"effect":"split_beam","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ffffff","#fffb00","#00f0ff"],"speed":6,"bg":0}},{"effect":"scanner","opacity":80,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#00f0ff"],"dir":0,"speed":4,"width":2,"trail":6}},{"effect":"plasma","opacity":75,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ff00a0","#5a00d6","#0030c8"],"speed":4,"size":6}}]"##),
("Цифровой код", r##"[{"effect":"splash","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#d4ffd4","#00ff41"],"size":5}},{"effect":"solid","opacity":70,"blend":3,"enabled":true,"keys":[32,46,47,48],"params":{"stops":["#9dffb4"]}},{"effect":"matrix","opacity":100,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"speed":5,"density":6,"trail":6}}]"##),
("Цветение сакуры", r##"[{"effect":"trail","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ffffff","#ffd6e7"],"fade":4}},{"effect":"confetti","opacity":90,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ffffff","#ff9ad5"],"speed":3,"density":4}},{"effect":"gradient","opacity":70,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ff4f93","#ff9ec4","#a85cff"],"pattern":1,"speed":2,"size":2}}]"##),
("Глубокий космос", r##"[{"effect":"comets","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ffffff","#8fd3ff"],"speed":4,"density":2,"angle":20,"trail":7}},{"effect":"stars","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"speed":3,"density":6,"bg":0}},{"effect":"spiral","opacity":35,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#0a0f5c","#4b0f8a","#0f4c8a"],"speed":2,"arms":2,"twist":6}}]"##),
("Вулкан", r##"[{"effect":"cross","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#fff3b0","#ffc800"],"speed":5}},{"effect":"fire","opacity":70,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#8a0000","#ff3c00","#ffb300"],"speed":4,"height":3}},{"effect":"lava","opacity":90,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"speed":3,"count":5,"size":5,"bg":8}}]"##),
("Гроза", r##"[{"effect":"split_beam","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ffffff","#bfe6ff","#5c7dff"],"speed":8,"trail":4,"bg":0}},{"effect":"ripples","opacity":70,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#6fb7ff","#3a6bff"],"speed":8,"density":8,"size":3,"bg":0}},{"effect":"plasma","opacity":65,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#0b1550","#263a9c","#1b1f3f"],"speed":3,"size":7}}]"##),
("Для игр", r##"[{"effect":"trail","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ffffff"],"fade":3}},{"effect":"solid","opacity":100,"blend":0,"enabled":true,"keys":[32,46,47,48],"params":{"stops":["#ff2745"]}},{"effect":"solid","opacity":100,"blend":0,"enabled":true,"keys":[71,78,79,80],"params":{"stops":["#ff9156"]}},{"effect":"gradient","opacity":40,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#0050ff","#00c6ff"],"pattern":3,"speed":3}}]"##),
("Неоновый вихрь", r##"[{"effect":"splash","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ffffff","#00ffd0","#ff308c"],"size":6}},{"effect":"helix","opacity":100,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"speed":5,"size":5,"turns":2}}]"##),
("Праздник", r##"[{"effect":"fireworks","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"speed":5,"density":6}},{"effect":"confetti","opacity":60,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"speed":5,"density":4}},{"effect":"gradient","opacity":25,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#1a0f5c","#5c0f4c"],"pattern":3,"speed":2}}]"##),
("Дискотека", r##"[{"effect":"equalizer","opacity":100,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#00e5ff","#7b2fff","#ff2bd6"],"style":0,"gain":6}},{"effect":"bass","opacity":60,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"gain":6,"wave":true,"bg":10}}]"##),
("Тихий вечер", r##"[{"effect":"trail","opacity":80,"blend":2,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ffd9a0"],"fade":7}},{"effect":"gradient","opacity":40,"blend":0,"enabled":true,"keys":[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80],"params":{"stops":["#ff7a3d","#ffb36b","#d9508a"],"pattern":1,"speed":1,"size":2}}]"##),
];
