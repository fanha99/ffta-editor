FFTA Editor 0.2.0
===========

Tiếng Việt
----------
Công cụ sửa game Final Fantasy Tactics Advance (GBA). Không cần cài Python.
Chương trình KHÔNG kèm ROM hay dữ liệu game.

1. Chuẩn bị ROM bản USA do bạn tự dump, SHA-1
   4ac05441f4de70a4ec3dd932116346c61b8783d9
2. Chạy "FFTA Editor.exe" (mở hơi chậm vài giây vì phải tự giải nén).
3. Bấm "Tạo workspace", chọn file ROM, rồi chọn một thư mục trống.
4. Sửa, bấm kiểm tra, rồi xuất bản vá.

Nút chơi thử cần giả lập mGBA (https://mgba.io/downloads.html, bản portable
cho Windows): giải nén vào thirdparty\mGBA\ đặt cạnh file exe.

Nút "Xem bằng mGBA" ở trang Cảnh cần lõi mGBA libretro (mgba_libretro.dll, tại
https://buildbot.libretro.com/nightly/windows/x86_64/latest/mgba_libretro.dll.zip):
đặt file dll cạnh file exe.

Windows có thể cảnh báo "unrecognized app" vì file không được ký số.

Linux (x86_64)
Mới chạy thử trên Ubuntu 26.04 trong WSL. Cần glibc từ 2.43 trở lên.
Giải nén FFTA-Editor-linux-x86_64.tar.gz rồi chạy "./FFTA Editor"; các bước
còn lại như trên. Chơi thử: cài mgba-qt (sudo apt install mgba-qt), hoặc đặt
mGBA vào thirdparty/mGBA/ cạnh chương trình. "Xem bằng mGBA" cần
mgba_libretro.so đặt cạnh chương trình, tải tại
https://buildbot.libretro.com/nightly/linux/x86_64/latest/mgba_libretro.so.zip

English
-------
An editor for Final Fantasy Tactics Advance (GBA). No Python needed.
No ROM or game data is included.

1. Have the USA ROM you dumped yourself, SHA-1
   4ac05441f4de70a4ec3dd932116346c61b8783d9
2. Run "FFTA Editor.exe" (it takes a few seconds to unpack itself).
3. Press "New workspace", pick the ROM, then an empty folder.
4. Edit, check, export the patch.

Play test needs mGBA (https://mgba.io/downloads.html, the Windows portable
build) unpacked in thirdparty\mGBA\ next to the exe.

"In mGBA" on the Scenes page needs the mGBA libretro core (mgba_libretro.dll, from
https://buildbot.libretro.com/nightly/windows/x86_64/latest/mgba_libretro.dll.zip):
put the dll next to the exe.

Windows may warn about an unrecognized app: the file is not signed.

Linux (x86_64)
Only tried on Ubuntu 26.04 in WSL. Needs glibc 2.43 or newer.
Unpack FFTA-Editor-linux-x86_64.tar.gz and run "./FFTA Editor"; the other steps
are as above. Play test: install mgba-qt (sudo apt install mgba-qt), or put
mGBA in thirdparty/mGBA/ next to the program. "In mGBA" needs mgba_libretro.so
next to the program, from
https://buildbot.libretro.com/nightly/linux/x86_64/latest/mgba_libretro.so.zip

Qt for Python (PySide6, LGPL-3.0) is included: https://pyside.org
NumPy (BSD) is included: https://numpy.org
