import itertools
import queue
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from pypdf import PdfReader, PdfWriter
from tkinterdnd2 import DND_FILES, TkinterDnD


def hint_passwords(birth, name, digits, employee):
    dates = []
    year = ''
    if birth:
        date = datetime.strptime(birth, '%d/%m/%Y')
        dates = [date.strftime(fmt) for fmt in ('%d%m%Y', '%d%m%y', '%Y%m%d', '%d%m')]
        year = date.strftime('%Y')
    name = name.replace('đ', 'd').replace('Đ', 'D')
    name = ''.join(c for c in unicodedata.normalize('NFKD', name) if not unicodedata.combining(c) and c.isalnum())
    names = list(dict.fromkeys(x for x in (name, name.lower(), name.upper(), name.title()) if x))
    employees = list(dict.fromkeys(x for x in (employee, employee.lower(), employee.upper()) if x))
    groups = [dates, names, [digits] if digits else [], employees]
    seen = set()
    candidates = itertools.chain.from_iterable(groups)
    year_names = (x for name in names for x in (name + year, year + name) if year)
    pairs = (x for a, b in itertools.combinations(groups, 2) for left in a for right in b for x in (left + right, right + left))
    for candidate in itertools.chain(candidates, year_names, pairs):
        if candidate not in seen:
            seen.add(candidate)
            yield candidate


def dictionary_passwords(path):
    with open(path, encoding='utf-8-sig') as source:
        for line in source:
            yield line.rstrip('\r\n')


def numeric_passwords():
    for length in range(4, 9):
        for number in range(10 ** length):
            yield f'{number:0{length}d}'


def save_unlocked(reader, source):
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    source = Path(source)
    for index in itertools.count():
        suffix = '_unlocked' if index == 0 else f'_unlocked_{index}'
        destination = source.with_name(f'{source.stem}{suffix}.pdf')
        try:
            output = destination.open('xb')
        except FileExistsError:
            continue
        try:
            with output:
                writer.write(output)
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        return destination


class App(TkinterDnD.Tk):
    def __init__(self):
        super().__init__()
        self.title('Khôi phục mật khẩu PDF — Offline')
        self.iconbitmap(str(Path(__file__).resolve().parent / 'assets' / 'file-lock.ico'))
        self.geometry('720x650')
        self.minsize(620, 590)
        self.events = queue.Queue()
        self.cancel = threading.Event()
        self.worker = None
        self.pdf = tk.StringVar()
        self.dictionary = tk.StringVar()
        self.mode = tk.StringVar(value='hints')
        self.birth = tk.StringVar()
        self.name = tk.StringVar()
        self.digits = tk.StringVar()
        self.employee = tk.StringVar()
        self.status = tk.StringVar(value='Chọn PDF và chế độ khôi phục.')
        self.progress = tk.StringVar(value='Đã thử: 0 | Tốc độ: 0 mật khẩu/giây')
        self.current = tk.StringVar(value='Đang thử: —')
        self.build_ui()
        self.after(100, self.poll)
        self.protocol('WM_DELETE_WINDOW', self.close)

    def build_ui(self):
        frame = ttk.Frame(self, padding=16)
        frame.pack(fill='both', expand=True)
        frame.columnconfigure(1, weight=1)
        drop = tk.Label(frame, text='Kéo thả file PDF vào đây\nhoặc bấm Chọn PDF', relief='groove', borderwidth=2, pady=20)
        drop.grid(row=0, column=0, columnspan=3, sticky='ew', pady=(0, 8))
        drop.drop_target_register(DND_FILES)
        drop.dnd_bind('<<Drop>>', self.on_drop)
        ttk.Entry(frame, textvariable=self.pdf).grid(row=1, column=0, columnspan=2, sticky='ew', padx=(0, 8))
        ttk.Button(frame, text='Chọn PDF', command=self.choose_pdf).grid(row=1, column=2)
        box = ttk.LabelFrame(frame, text='Chế độ khôi phục', padding=10)
        box.grid(row=2, column=0, columnspan=3, sticky='ew', pady=12)
        box.columnconfigure(1, weight=1)
        ttk.Radiobutton(box, text='Gợi ý phiếu lương', variable=self.mode, value='hints').grid(row=0, column=0, columnspan=3, sticky='w')
        fields = [('Ngày sinh (DD/MM/YYYY)', self.birth), ('Họ tên', self.name), ('4–6 số cuối SĐT/CCCD', self.digits), ('Mã nhân viên', self.employee)]
        for row, (label, variable) in enumerate(fields, 1):
            ttk.Label(box, text=label).grid(row=row, column=0, sticky='w', padx=(0, 10), pady=3)
            ttk.Entry(box, textvariable=variable).grid(row=row, column=1, columnspan=2, sticky='ew', pady=3)
        ttk.Radiobutton(box, text='File từ điển UTF-8', variable=self.mode, value='dictionary').grid(row=5, column=0, columnspan=3, sticky='w', pady=(10, 3))
        ttk.Entry(box, textvariable=self.dictionary).grid(row=6, column=0, columnspan=2, sticky='ew', padx=(0, 8))
        ttk.Button(box, text='Chọn TXT', command=self.choose_dictionary).grid(row=6, column=2)
        ttk.Radiobutton(box, text='Brute-force số: 4 đến 8 chữ số, kể cả số 0 đầu', variable=self.mode, value='numeric').grid(row=7, column=0, columnspan=3, sticky='w', pady=(10, 0))
        buttons = ttk.Frame(frame)
        buttons.grid(row=3, column=0, columnspan=3, sticky='w')
        self.start_button = ttk.Button(buttons, text='Bắt đầu', command=self.start)
        self.start_button.pack(side='left', padx=(0, 8))
        self.stop_button = ttk.Button(buttons, text='Dừng', command=self.stop, state='disabled')
        self.stop_button.pack(side='left')
        ttk.Label(frame, textvariable=self.status, wraplength=670).grid(row=4, column=0, columnspan=3, sticky='w', pady=(16, 4))
        ttk.Label(frame, textvariable=self.progress).grid(row=5, column=0, columnspan=3, sticky='w')
        ttk.Label(frame, textvariable=self.current, wraplength=670).grid(row=6, column=0, columnspan=3, sticky='w', pady=(4, 0))

    def on_drop(self, event):
        paths = self.tk.splitlist(event.data)
        if len(paths) != 1 or Path(paths[0]).suffix.lower() != '.pdf':
            messagebox.showerror('File không hợp lệ', 'Hãy thả đúng một file PDF.')
        else:
            self.pdf.set(paths[0])

    def choose_pdf(self):
        path = filedialog.askopenfilename(filetypes=[('PDF', '*.pdf'), ('Tất cả file', '*.*')])
        if path:
            self.pdf.set(path)

    def choose_dictionary(self):
        path = filedialog.askopenfilename(filetypes=[('Text', '*.txt'), ('Tất cả file', '*.*')])
        if path:
            self.dictionary.set(path)

    def start(self):
        pdf, mode, dictionary = self.pdf.get().strip(), self.mode.get(), self.dictionary.get().strip()
        birth, name, digits, employee = (v.get().strip() for v in (self.birth, self.name, self.digits, self.employee))
        if not Path(pdf).is_file() or Path(pdf).suffix.lower() != '.pdf':
            messagebox.showerror('Lỗi', 'Hãy chọn file PDF tồn tại.')
            return
        if mode == 'dictionary' and not Path(dictionary).is_file():
            messagebox.showerror('Lỗi', 'Hãy chọn file từ điển tồn tại.')
            return
        if mode == 'hints':
            if not any((birth, name, digits, employee)):
                messagebox.showerror('Lỗi', 'Nhập ít nhất một thông tin gợi ý.')
                return
            try:
                if birth:
                    datetime.strptime(birth, '%d/%m/%Y')
                if digits and (not digits.isascii() or not digits.isdigit() or not 4 <= len(digits) <= 6):
                    raise ValueError('Số cuối SĐT/CCCD phải gồm 4–6 chữ số.')
            except ValueError as error:
                messagebox.showerror('Gợi ý không hợp lệ', str(error))
                return
        self.cancel.clear()
        self.start_button.config(state='disabled')
        self.stop_button.config(state='normal')
        self.status.set('Đang kiểm tra PDF...')
        self.progress.set('Đã thử: 0 | Tốc độ: 0 mật khẩu/giây')
        self.current.set('Đang thử: —')
        self.worker = threading.Thread(target=self.recover, args=(pdf, mode, dictionary, birth, name, digits, employee), daemon=True)
        self.worker.start()

    def recover(self, pdf, mode, dictionary, birth, name, digits, employee):
        count, last_update = 0, 0.0
        started = time.monotonic()
        try:
            with open(pdf, 'rb') as source:
                reader = PdfReader(source)
                if not reader.is_encrypted:
                    self.events.put(('info', 'PDF này không được mã hóa.'))
                    return
                if mode == 'hints':
                    candidates = hint_passwords(birth, name, digits, employee)
                elif mode == 'dictionary':
                    candidates = dictionary_passwords(dictionary)
                else:
                    candidates = numeric_passwords()
                for password in itertools.chain([''], candidates):
                    if self.cancel.is_set():
                        self.events.put(('info', 'Đã dừng theo yêu cầu.'))
                        return
                    count += 1
                    if reader.decrypt(password):
                        output = save_unlocked(reader, pdf)
                        self.events.put(('success', (password, str(output), count)))
                        return
                    now = time.monotonic()
                    if now - last_update >= 0.25:
                        self.events.put(('progress', (count, count / max(now - started, 0.001), password)))
                        last_update = now
                self.events.put(('info', f'Không tìm thấy mật khẩu sau {count:,} lần thử.'))
        except Exception as error:
            self.events.put(('error', f'{type(error).__name__}: {error}'))
        finally:
            self.events.put(('done', None))

    def stop(self):
        self.cancel.set()
        self.status.set('Đang dừng...')
        self.stop_button.config(state='disabled')

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == 'progress':
                    count, speed, password = value
                    self.status.set('Đang thử mật khẩu...')
                    self.progress.set(f'Đã thử: {count:,} | Tốc độ: {speed:,.1f} mật khẩu/giây')
                    self.current.set(f'Đang thử: {password or "(mật khẩu rỗng)"}')
                elif kind == 'success':
                    password, output, count = value
                    self.status.set('Đã tìm thấy mật khẩu và lưu PDF.')
                    self.progress.set(f'Đã thử: {count:,}')
                    self.current.set(f'Mật khẩu: {password or "(mật khẩu rỗng)"}')
                    messagebox.showinfo('Thành công', f'Mật khẩu: {password or "(mật khẩu rỗng)"}\n\nFile đã lưu:\n{output}')
                elif kind == 'info':
                    self.status.set(value)
                    messagebox.showinfo('Kết quả', value)
                elif kind == 'error':
                    self.status.set('Có lỗi.')
                    messagebox.showerror('Lỗi', value)
                elif kind == 'done':
                    self.start_button.config(state='normal')
                    self.stop_button.config(state='disabled')
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def close(self):
        self.cancel.set()
        self.destroy()


if __name__ == '__main__':
    App().mainloop()
