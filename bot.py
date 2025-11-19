import asyncio
import logging
import sqlite3
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton, FSInputFile
)

# --- КОНФИГУРАЦИЯ ---
API_TOKEN = '8560157596:AAH4QcetUrXcmjTeYDgflUtHvSEAATjl2DQ'
OWNER_ID = 8134413995  # ЗАМЕНИТЕ НА ВАШ ЦИФРОВОЙ ID (можно узнать у бота @userinfobot)

# Настройка логгирования
logging.basicConfig(level=logging.INFO)

# Инициализация бота и диспетчера
bot = Bot(token=API_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# --- БАЗА ДАННЫХ (SQLite) ---
def db_start():
    conn = sqlite3.connect('school.db')
    cur = conn.cursor()
    # Таблица учителей
    cur.execute('''CREATE TABLE IF NOT EXISTS teachers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    photo_id TEXT,
                    fio TEXT,
                    cabinet TEXT,
                    subjects TEXT,
                    info TEXT
                )''')
    # Таблица админов (кроме владельца)
    cur.execute('''CREATE TABLE IF NOT EXISTS admins (user_id INTEGER PRIMARY KEY)''')
    conn.commit()
    conn.close()

def add_teacher_to_db(data):
    conn = sqlite3.connect('school.db')
    cur = conn.cursor()
    cur.execute("INSERT INTO teachers (photo_id, fio, cabinet, subjects, info) VALUES (?, ?, ?, ?, ?)",
                (data['photo'], data['fio'], data['cabinet'], data['subjects'], data['info']))
    conn.commit()
    conn.close()

def get_all_teachers_short():
    conn = sqlite3.connect('school.db')
    cur = conn.cursor()
    cur.execute("SELECT fio FROM teachers")
    rows = cur.fetchall()
    conn.close()
    return [row[0] for row in rows]

def search_teachers_db(query):
    conn = sqlite3.connect('school.db')
    cur = conn.cursor()
    # Ищем по ФИО, кабинету или предмету
    pattern = f"%{query}%"
    cur.execute("""SELECT * FROM teachers 
                   WHERE lower(fio) LIKE lower(?) 
                   OR lower(cabinet) LIKE lower(?) 
                   OR lower(subjects) LIKE lower(?)""", (pattern, pattern, pattern))
    rows = cur.fetchall()
    conn.close()
    return rows

def get_teacher_by_id(t_id):
    conn = sqlite3.connect('school.db')
    cur = conn.cursor()
    cur.execute("SELECT * FROM teachers WHERE id = ?", (t_id,))
    row = cur.fetchone()
    conn.close()
    return row

def is_admin(user_id):
    if user_id == OWNER_ID:
        return True
    conn = sqlite3.connect('school.db')
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM admins WHERE user_id = ?", (user_id,))
    res = cur.fetchone()
    conn.close()
    return res is not None

def add_new_admin(user_id):
    conn = sqlite3.connect('school.db')
    cur = conn.cursor()
    try:
        cur.execute("INSERT INTO admins (user_id) VALUES (?)", (user_id,))
        conn.commit()
        return True
    except:
        return False
    finally:
        conn.close()

# --- МАШИНА СОСТОЯНИЙ (FSM) ---
class TeacherSetup(StatesGroup):
    waiting_for_photo = State()
    waiting_for_fio = State()
    waiting_for_cabinet = State()
    waiting_for_subjects = State() # Добавил отдельный шаг для предмета для удобства
    waiting_for_info = State()
    confirmation = State()
    # Для редактирования
    choosing_edit_field = State()
    editing_field = State()

class AdminManage(StatesGroup):
    waiting_for_new_admin_id = State()

class UserSearch(StatesGroup):
    # Храним IDs сообщений результатов поиска, чтобы удалять их
    last_search_msg_ids = State() 

# --- КЛАВИАТУРЫ ---
def get_main_keyboard(user_id):
    kb = [
        [KeyboardButton(text="Нет нужного варианта")]
    ]
    # Если админ, добавляем админские фишки (список учителей пока не влазит в кнопки, сделаем просто меню)
    if is_admin(user_id):
         # Пример динамических кнопок учителей (осторожно, если их много - лимит телеграм)
        teachers = get_all_teachers_short()
        # Разбиваем по 2 кнопки в ряд
        teacher_buttons = [KeyboardButton(text=t) for t in teachers]
        chunked = [teacher_buttons[i:i + 2] for i in range(0, len(teacher_buttons), 2)]
        kb.extend(chunked)
        
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)

# --- ХЕНДЛЕРЫ: ОБЩИЕ ---

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    text = (
        "Здравствуйте.\n\n"
        "Для поиска преподавателя введите, пожалуйста, известные Вам данные: "
        "Фамилию, номер кабинета или название предмета."
    )
    await message.answer(text, reply_markup=get_main_keyboard(message.from_user.id))

@dp.message(Command("add_admin"))
async def cmd_add_admin(message: types.Message, state: FSMContext):
    if message.from_user.id != OWNER_ID:
        return
    await message.answer("Пришлите ID пользователя, которого сделать админом:")
    await state.set_state(AdminManage.waiting_for_new_admin_id)

@dp.message(AdminManage.waiting_for_new_admin_id)
async def process_add_admin(message: types.Message, state: FSMContext):
    try:
        new_id = int(message.text)
        if add_new_admin(new_id):
            await message.answer(f"Пользователь {new_id} назначен администратором.")
        else:
            await message.answer("Этот пользователь уже админ.")
    except ValueError:
        await message.answer("Нужно прислать число (ID).")
    await state.clear()

# --- ХЕНДЛЕРЫ: АДМИНКА (ДОБАВЛЕНИЕ УЧИТЕЛЯ) ---

@dp.message(Command("setup"))
async def cmd_setup(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await message.answer("У вас нет прав для этой команды.")
        return
    
    await message.answer("Начинаем создание анкеты учителя.\n1. Пришлите ФОТО учителя.")
    await state.set_state(TeacherSetup.waiting_for_photo)

@dp.message(TeacherSetup.waiting_for_photo, F.photo)
async def process_photo(message: types.Message, state: FSMContext):
    # Берем самое большое фото
    photo_id = message.photo[-1].file_id
    await state.update_data(photo=photo_id)
    await message.answer("2. Пришлите ФИО учителя.")
    await state.set_state(TeacherSetup.waiting_for_fio)

@dp.message(TeacherSetup.waiting_for_fio)
async def process_fio(message: types.Message, state: FSMContext):
    await state.update_data(fio=message.text)
    await message.answer("3. Пришлите номер КАБИНЕТА.")
    await state.set_state(TeacherSetup.waiting_for_cabinet)

@dp.message(TeacherSetup.waiting_for_cabinet)
async def process_cabinet(message: types.Message, state: FSMContext):
    await state.update_data(cabinet=message.text)
    await message.answer("4. Пришлите предметы, которые он ведет.")
    await state.set_state(TeacherSetup.waiting_for_subjects)

@dp.message(TeacherSetup.waiting_for_subjects)
async def process_subjects(message: types.Message, state: FSMContext):
    await state.update_data(subjects=message.text)
    await message.answer("5. Пришлите дополнительную ИНФОРМАЦИЮ о нем.")
    await state.set_state(TeacherSetup.waiting_for_info)

@dp.message(TeacherSetup.waiting_for_info)
async def process_info(message: types.Message, state: FSMContext):
    await state.update_data(info=message.text)
    data = await state.get_data()
    
    # Формируем предпросмотр
    preview_text = (
        f"{data['fio']}, {data['subjects']}, Кабинет: {data['cabinet']}, {data['info']}"
    )
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Сохранить", callback_data="admin_confirm_save"),
         InlineKeyboardButton(text="❌ Отмена/Ред.", callback_data="admin_confirm_cancel")]
    ])
    
    await message.answer_photo(
        photo=data['photo'],
        caption=f"Проверьте данные:\n\n{preview_text}",
        reply_markup=kb
    )
    await state.set_state(TeacherSetup.confirmation)

# Обработка кнопок подтверждения админа
@dp.callback_query(TeacherSetup.confirmation, F.data == "admin_confirm_save")
async def save_teacher_confirm(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    add_teacher_to_db(data)
    await callback.message.edit_caption(caption=f"✅ АНКЕТА СОХРАНЕНА!\n{callback.message.caption}")
    await callback.message.answer("Учитель добавлен. Клавиатура обновлена.", reply_markup=get_main_keyboard(callback.from_user.id))
    await state.clear()

@dp.callback_query(TeacherSetup.confirmation, F.data == "admin_confirm_cancel")
async def cancel_teacher_options(callback: types.CallbackQuery, state: FSMContext):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🗑 Удалить анкету", callback_data="admin_action_delete")],
        [InlineKeyboardButton(text="✏️ Редактировать", callback_data="admin_action_edit")]
    ])
    await callback.message.edit_reply_markup(reply_markup=kb)

@dp.callback_query(TeacherSetup.confirmation, F.data == "admin_action_delete")
async def delete_draft(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.delete()
    await callback.message.answer("Создание анкеты отменено.")
    await state.clear()

@dp.callback_query(TeacherSetup.confirmation, F.data == "admin_action_edit")
async def edit_draft_menu(callback: types.CallbackQuery, state: FSMContext):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="ФИО", callback_data="edit_field_fio"),
         InlineKeyboardButton(text="Кабинет", callback_data="edit_field_cabinet")],
        [InlineKeyboardButton(text="Предметы", callback_data="edit_field_subjects"),
         InlineKeyboardButton(text="Инфо", callback_data="edit_field_info")]
    ])
    await callback.message.edit_caption(caption="Что хотите изменить?", reply_markup=kb)
    await state.set_state(TeacherSetup.choosing_edit_field)

@dp.callback_query(TeacherSetup.choosing_edit_field)
async def ask_new_value(callback: types.CallbackQuery, state: FSMContext):
    field = callback.data.split("_")[-1] # fio, cabinet, etc.
    await state.update_data(current_edit_field=field)
    await callback.message.answer(f"Введите новое значение для: {field}")
    await state.set_state(TeacherSetup.editing_field)

@dp.message(TeacherSetup.editing_field)
async def save_new_value(message: types.Message, state: FSMContext):
    data = await state.get_data()
    field = data['current_edit_field']
    await state.update_data({field: message.text})
    
    # Возвращаемся к подтверждению (повторяем логику process_info но без перезагрузки фото)
    data = await state.get_data()
    preview_text = f"{data['fio']}, {data['subjects']}, Кабинет: {data['cabinet']}, {data['info']}"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Сохранить", callback_data="admin_confirm_save"),
         InlineKeyboardButton(text="❌ Отмена/Ред.", callback_data="admin_confirm_cancel")]
    ])
    await message.answer_photo(photo=data['photo'], caption=f"Обновленные данные:\n\n{preview_text}", reply_markup=kb)
    await state.set_state(TeacherSetup.confirmation)


# --- ХЕНДЛЕРЫ: ПОИСК ПОЛЬЗОВАТЕЛЯ ---

@dp.message(F.text == "Нет нужного варианта")
async def no_variant_handler(message: types.Message, state: FSMContext):
    # Удаляем старые варианты если были
    data = await state.get_data()
    msg_ids = data.get('last_search_msg_ids', [])
    for mid in msg_ids:
        try:
            await bot.delete_message(chat_id=message.chat.id, message_id=mid)
        except:
            pass
    await state.update_data(last_search_msg_ids=[])
    
    await message.answer("Пожалуйста, уточните запрос (введите другие данные ФИО или кабинета) для расширенного поиска.")

@dp.message(F.text)
async def search_handler(message: types.Message, state: FSMContext):
    # Если это процесс настройки админа - игнорируем
    if await state.get_state() is not None:
        return

    query = message.text
    results = search_teachers_db(query)
    
    if not results:
        await message.answer("К сожалению, совпадений не найдено. Попробуйте ввести только фамилию или номер кабинета.")
        return

    # Сохраняем ID отправленных сообщений, чтобы потом удалить "лишние"
    sent_messages = []
    
    await message.answer(f"Найдено совпадений: {len(results)}")
    
    for row in results:
        # row: (id, photo_id, fio, cabinet, subjects, info)
        t_id, photo_id, fio, cabinet, subjects, info = row
        
        # Изначально показываем кратко
        short_text = f"👤 {fio}\n🚪 Кабинет: {cabinet}\n📚 {subjects}"
        
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="✅", callback_data=f"user_select_{t_id}"),
                InlineKeyboardButton(text="❌", callback_data=f"user_hide_{t_id}")
            ]
        ])
        
        sent_msg = await message.answer_photo(photo=photo_id, caption=short_text, reply_markup=kb)
        sent_messages.append(sent_msg.message_id)

    # Сохраняем список ID сообщений в состояние пользователя
    await state.update_data(last_search_msg_ids=sent_messages)

@dp.callback_query(F.data.startswith("user_select_"))
async def user_select_teacher(callback: types.CallbackQuery, state: FSMContext):
    t_id = int(callback.data.split("_")[2])
    row = get_teacher_by_id(t_id)
    
    if not row:
        await callback.answer("Данные устарели.", show_alert=True)
        return

    t_id, photo_id, fio, cabinet, subjects, info = row
    
    # Полный текст
    full_text = f"✅ ВЫБРАН ПРЕПОДАВАТЕЛЬ\n\n👤 {fio}\n🚪 Кабинет: {cabinet}\n📚 Предметы: {subjects}\nℹ️ Информация: {info}"
    
    # Редактируем текущее сообщение (убираем кнопки)
    await callback.message.edit_caption(caption=full_text, reply_markup=None)
    
    # Удаляем все ОСТАЛЬНЫЕ сообщения из этого поиска
    data = await state.get_data()
    msg_ids = data.get('last_search_msg_ids', [])
    
    current_msg_id = callback.message.message_id
    
    for mid in msg_ids:
        if mid != current_msg_id:
            try:
                await bot.delete_message(chat_id=callback.message.chat.id, message_id=mid)
            except:
                pass # Сообщение уже могло быть удалено
                
    await state.update_data(last_search_msg_ids=[]) # Очищаем список
    await callback.answer()

@dp.callback_query(F.data.startswith("user_hide_"))
async def user_hide_teacher(callback: types.CallbackQuery):
    # Просто удаляем это сообщение
    await callback.message.delete()
    await callback.answer("Скрыто")

# --- ЗАПУСК ---
async def main():
    db_start()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
echo "# tgbot" >> README.md
git init
git add README.md
git commit -m "first commit"
git branch -M main
git remote add origin https://github.com/armrobloxwork-rgb/tgbot.git
git push -u origin main
