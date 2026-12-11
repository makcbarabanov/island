# Иконки способов связи

Формат: 40×40, прозрачный фон, `currentColor`.
Встраивать inline или CSS mask (не `<img>`), чтобы цвет шёл из токенов Острова.

| Файл | Источник сверки |
|------|-----------------|
| telegram.svg | Simple Icons (канонический path бренда Telegram) |
| whatsapp.svg | Simple Icons (канонический path бренда WhatsApp) |
| vk.svg | Simple Icons (канонический path бренда VK) |
| max.svg | Официальный знак MAX из брендбука [go.max.ru/brandbook](https://go.max.ru/brandbook) → `max-dark.zip` / `Max dark.svg` (силуэт из luminance mask, заливка `currentColor`) |
| email.svg | Конверт из архива Михалыча (не бренд-знак) |

`max.source-dark.svg` — исходный официальный файл без правок геометрии (для аудита).

Состояния кнопки: нейтральный `--island-text-muted`; активный `--island-accent` + `--island-accent-soft`; сохранённый `--island-accent-dark` + галочка сохранения.
