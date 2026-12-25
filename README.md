# FFTA Editor

[Tiếng Việt](#tiếng-việt) · [English](#english)

## Tiếng Việt

Công cụ sửa game **Final Fantasy Tactics Advance** (GBA) trên Windows (Linux
mới chạy thử trên Ubuntu 26.04 trong WSL): làm
nhiệm vụ mới, sửa lời thoại, nhân vật, bản đồ, rồi xuất thành bản vá để chơi.
Không kèm ROM hay dữ liệu game.

### Cần có

- Windows. Linux x86_64 mới chạy thử trên Ubuntu 26.04 trong WSL; cách chạy
  và đóng gói: [docs/tools.md](docs/tools.md#on-linux).
- ROM **bản USA** do bạn tự dump, SHA-1
  `4ac05441f4de70a4ec3dd932116346c61b8783d9`.
- Muốn bấm "Chơi thử" thì cần [mGBA](https://mgba.io/downloads.html) bản
  portable, giải nén vào `thirdparty\mGBA\` đặt cạnh file exe.

### Bắt đầu

1. Tải `FFTA-Editor.zip` ở trang
   [Releases](https://github.com/fanha99/ffta-editor/releases) và giải nén.
2. Chạy `FFTA Editor.exe` (mở hơi chậm vài giây). Windows có thể cảnh báo
   "unrecognized app" vì file không được ký số.
3. Bấm **Tạo workspace**, chọn file ROM, rồi chọn một thư mục trống.
4. Sửa, bấm **Kiểm tra**, **Chơi thử**, rồi **Xuất patch**.

ROM gốc không bao giờ bị ghi đè.

### Sửa được gì

- Nhiệm vụ: thêm trận đánh và nhiệm vụ phái quân mới, cảnh mở màn, cách thắng.
- Trận đánh có sẵn, luật, lịch luật, án phạt, AI.
- Job, kỹ năng, vật phẩm, unit đặc biệt, tên thành viên clan.
- Kịch bản cảnh có sẵn trong game: sửa từng dòng bằng form (chọn lệnh, nhân vật, câu thoại), thêm, chuyển, bỏ; chữ thoại sửa ở trang Thoại.
- Lời thoại, chân dung, hình màn hình, sprite, hiệu ứng phép, nhạc.
- Bản đồ: chép hoặc tạo từ ảnh, tô địa hình, mở bằng Tiled. Địa điểm trên bản
  đồ thế giới.

Vẽ hình và soạn nhạc làm bằng phần mềm của bạn, rồi thay file trong cửa sổ;
nút **Xuất để sửa…** đưa file của game vào workspace để sửa.

### Chia sẻ mod

Gửi file patch (`.bps` hoặc `.ips`) hoặc file `.fftamod` (chỉ chứa phần bạn đã
sửa). Đừng chia sẻ ROM hay thư mục workspace vì chúng chứa dữ liệu game.

### Lưu ý

Đây là bản 0.2.0. Hầu hết chỉ mới được thử trên giả lập, chưa chơi trọn một
campaign, và không phải trang nào cũng đã được thử trong game. Hãy giữ bản sao
file save.

## English

A Windows editor (on Linux only tried on Ubuntu 26.04 in WSL) for
**Final Fantasy Tactics Advance** (GBA): make new
missions, change dialogue, characters and maps, and export a patch to play.
No ROM or game data is included.

### You need

- Windows. Linux x86_64 has only been tried on Ubuntu 26.04 in WSL; how to run
  and package it: [docs/tools.md](docs/tools.md#on-linux).
- The **USA** ROM you dumped yourself, SHA-1
  `4ac05441f4de70a4ec3dd932116346c61b8783d9`.
- For **Play test**, the portable build of
  [mGBA](https://mgba.io/downloads.html), unpacked into `thirdparty\mGBA\` next
  to the exe.

### Start

1. Download `FFTA-Editor.zip` from
   [Releases](https://github.com/fanha99/ffta-editor/releases) and unpack it.
2. Run `FFTA Editor.exe` (it takes a few seconds to open). Windows may warn
   about an unrecognized app: the file is not signed.
3. Press **New workspace**, pick the ROM, then an empty folder.
4. Edit, **Check**, **Play test**, then **Export patch**.

Your ROM is never written to.

### What you can edit

- Missions: new battles and dispatches, opening scenes, how a battle is won.
- The game’s battles, laws, the law calendar, penalties, AI rules.
- Jobs, abilities, items, special units, names of clan members.
- The game's own scenes: edit each step in a form (command, characters and line picked from lists), add, move and remove steps; the text is edited on the Dialogue page.
- Dialogue, portraits, screens, unit sprites, spell graphics, songs.
- Maps: copy one or make one from a picture, paint terrain, open it in Tiled.
  Places on the world map.

Drawing and composing are done in your own programs; the window replaces files,
and **Export to edit…** puts the game's files into the workspace to be edited.

### Sharing a mod

Share the patch (`.bps` or `.ips`) or the `.fftamod` (only what you changed).
Do not share a ROM or a workspace folder: they hold game data.

### Note

This is version 0.2.0. Most of it has only been tried in an emulator, no
campaign-length playthrough has been made, and not every page has been checked
in game. Keep a copy of your save.

## For developers

Running from source, command-line tools and ROM format notes are in
[`docs/`](docs/tools.md).

## Licence

[MIT](LICENSE). The program includes Qt for Python
([PySide6](https://pyside.org), LGPL-3.0) and
[NumPy](https://numpy.org) (BSD). Final Fantasy Tactics Advance belongs
to Square Enix; this project is not affiliated with them.
