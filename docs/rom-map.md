# Bản đồ lưu trữ trong ROM

Bản đồ nơi lưu dữ liệu trong ROM FFTA bản USA. Đo lại phần đã biết bằng `python research/rom_map.py`; chi tiết định dạng ở [formats.md](formats.md).

Mỗi khối dưới đây là một bảng hoặc kho dữ liệu đã đọc được, kèm địa chỉ trong ROM bản USA. Mũi tên bắt đầu ở bản ghi **giữ** liên kết và trỏ tới thứ được nhắc tới. Thứ được nhắc tới không biết ai trỏ tới nó.

- **Unit và ô xuất phát**: Nằm trong vùng liền nhau của chính chúng. Liên kết với trận lưu ở bản ghi encounter, không lưu trong unit.
- **Text**: Không nằm ở một nơi. Có chín bảng chuỗi, kho hội thoại cốt truyện, 29 bank ngoài kho và một bank cấu hình. Bản ghi giữ chỉ mục chuỗi, script giữ id tin nhắn.
- **Scene và hội thoại**: Lệnh message chỉ có id và người nói. Bank nào thì do dòng event của scene quyết định, không nằm trong lệnh.

## Chuỗi từ nhiệm vụ đến unit trong trận

![sơ đồ](rom-map/chuoi-nhiem-vu-unit.svg)

Mũi tên xuất phát từ bản ghi lưu liên kết. Unit và danh sách ô xuất phát không có id encounter: chỉ encounter biết chúng nằm ở đâu và có bao nhiêu. Hai trận có thể dùng chung một bản đồ, vì chỉ encounter lưu số bản đồ.

Với mục trận đấu có `+4` khác 0 (49 bản ghi), đội địch lấy từ encounter ở `+4` còn bản đồ và ô xuất phát lấy từ encounter ở `+2`. Các bản ghi 225–255 là clan lang thang.

## Text nằm ở đâu và ai trỏ tới nó

![sơ đồ](rom-map/text.svg)

Bản ghi dữ liệu giữ một chỉ mục vào bảng chuỗi. Script giữ id tin nhắn; bank lấy từ dòng event của scene. Màn hình giao diện lấy chuỗi bằng chỉ mục nằm trong mã, và chưa có bản đồ cho biết màn nào dùng bank ngoài kho nào.

## Job, danh sách học và kỹ năng

![sơ đồ](rom-map/ky-nang-hoc.svg)

Job giữ tộc (chọn danh sách) và mục đầu, mục cuối của mình trong đó. Vật phẩm dạy theo cặp job và số mục. Khung nét đứt là mã hoặc bảng con trỏ hàm.

## Bản đồ thế giới

![sơ đồ](rom-map/the-gioi.svg)

Phần lớn bảng xếp theo số địa điểm n. Địa điểm nằm ở ô nào là do người chơi đặt, nên liên kết đó ở trong save.

## Luật và thẻ

![sơ đồ](rom-map/luat-the.svg)

Tham số của luật trỏ tới bảng nào là tuỳ kiểu kiểm tra ở +4.

## Hình và lệnh script

![sơ đồ](rom-map/hinh-script.svg)

Bốn sơ đồ trên vẽ bằng `python research/rom_map_svg.py`: thêm bảng thì thêm một dòng vào danh sách trong đó; script báo lỗi nếu địa chỉ chưa có trong bảng địa chỉ bên dưới.

## Còn bao nhiêu chưa biết

Đo ngày 25/12 bằng `research/rom_map.py`: vùng nào công cụ giải nén hoặc đọc được, hoặc đã ghi độ dài trong tài liệu, thì tính là đã biết. Vùng code chạy từ RAM, các gói nén chỉ tìm được qua con trỏ, và đúng những byte mà trình phát spell, hiệu ứng cảnh và phần xuất ảnh world map đọc cũng được tính (ghi lại khi chạy, nên dữ liệu mới của các phần này tự vào).

- **Đã biết: 59,9%**: 10.052.708 byte trong 16.777.216.
- **Trống: 36,0%**: 6.047.977 byte chỉ toàn 0x00/0xFF, gần như hết là phần cuối ROM.
- **Chưa biết: 4,0%**: khoảng 0,68 MB, rải thành nhiều đoạn.

| Đoạn chưa tính được | Byte | 0x00/0xFF | Ghi chú |
|---|---|---|---|
| `0x089F830E–0x08A1926C` | 135.006 | 12% | trong kho hội thoại; có thể là tin không nén mà script không đếm (chưa kiểm) |
| `0x08985078–0x089951A0` | 65.832 | 33% | giữa đồ họa đoạn mở đầu |
| `0x0841CE48–0x08422764` | 22.812 | 41% | sau ba bộ bảng màu unit; chưa rõ |
| `0x0899A39C–0x0899F31C` | 20.352 | 80% | phần lớn trống |
| `0x089F21BA–0x089F5D36` | 15.228 | 17% | trong kho hội thoại |
| `0x0880441C–0x08807B1C` | 14.080 | 75% | trong vùng tile sprite |
| `0x085042C4–0x08506C58` | 10.644 | 34% | sau 29 bank text; chưa rõ |
| `0x089F5DB0–0x089F82CA` | 9.498 | 5% | trong kho hội thoại |
| `0x08431A59–0x08433330` | 6.359 | 0% | gần như một màu tô phẳng khi vẽ thành tile; chưa rõ |
| `0x084F6FD8–0x084F8050` | 4.216 | 42% | chưa rõ |
| `0x083A5188–0x083A6030` | 3.752 | 10% | chưa rõ |
| `0x089556B8–0x089564FC` | 3.652 | 16% | chưa rõ |
| `0x083A3E54–0x083A4C88` | 3.636 | 9% | giữa các bảng nạp của phép; có lẽ của phép chưa phát được |
| `0x0869AAD4–0x0869B89C` | 3.528 | 30% | giữa map và tile sprite |
| `0x0894B3E6–0x0894C028` | 3.138 | 48% | giữa các script màu của phép |

Giữa `0x08397218` và `0x08424F4C` có 30 gói nén ('A7' và kiểu nén riêng của game, 84 KB) được con trỏ trỏ tới nhưng chưa rõ chỗ nào dùng.

## Code chạy từ RAM

Đã so từng byte với IWRAM trong mGBA. Con trỏ hoặc lệnh gọi vào các địa chỉ RAM này thực ra là code ở địa chỉ ROM bên cạnh.

| ROM | Chạy ở | Byte | Hàm chép | Nội dung |
|---|---|---|---|---|
| `0x080000FC` | `0x03000F10` | `0x140` | `0x0800058C` | bộ xử lý ngắt; vector ở 0x03007FFC trỏ tới |
| `0x08144594` | `0x030034DC` | `0x380` | `0x0814513C` | SoundMainRAM của thư viện âm thanh |
| `0x08A38A2C` | `0x03005E78` | `0xB0` | `0x08002768` | code |
| `0x08A38ADC` | `0x03005F28` | `0x248` | `0x0808F74C` | dữ liệu game sửa khi chạy |
| `0x08A38D24` | `0x03006170` | `0xBF8` | `0x0808F74C` | code, nạp sau phần đầu |
| `0x08005088, 0x080050C8` | `0x03002B70, 0x03002A00` | `0x40, 0x140` | `0x08004AC0` | code link máy |

Khối `0x08A38A2C–0x08A3991C` kết thúc đúng chỗ vùng trống bắt đầu. 18 điểm vào của nó nằm trong bảng con trỏ `0x0836D4B8` (3) và `0x0839401C` (15).

## Hình: một khối tile chứa nhiều hình

Tile của màn hình và sprite được lưu nối tiếp, nhiều hình chung một khối. Mảnh nào ghép thành hình nào ghi trong **bảng mảnh**: đầu bảng là các offset u32, mỗi hình là một u16 số mảnh rồi các bộ (attr0, attr1, attr2) của OAM. Không bảng nào ghi kích thước cả hình.

Hàm `0x080014C8` dựng OAM từ bảng mảnh: cộng toạ độ, số tile gốc, mức ưu tiên và hàng bảng màu; bỏ mảnh nằm ngoài màn hình. Cờ `0x10000000` lật ngang cả hình, `0x20000000` lật dọc; `0x1000` là mosaic, `0x2000` là 256 màu.

| Đối tượng | Địa chỉ | Ghi chú |
|---|---|---|
| Bảng mảnh bản đồ thế giới, menu | `0x0894EAE0–0x08950F4C` | 13 mục đã nối với tile và màu (`ffta/gfx/banks_low.json`) |
| Chữ ADVANCE và đốm sáng tiêu đề | `0x089A0390, 0x089A040C` | kịch bản ở 0x089A031C, 0x089A033C |
| Hoạt cảnh mở đầu | `0x089A0EBC–0x089A5658` | 17 bảng; bảng mô tả ở 0x083A9058 |
| Sprite đơn vị | `0x08852E7C` | bản ghi khung ở 0x088540FC, tile ở 0x0869B89C |
| Chân dung | `0x08417F88` | tile ở 0x083E105C |
| Hai bảng chưa rõ tile | `0x0894EB4C, 0x0894EB58` | không có con trỏ nào tới |
| Tilemap menu (nhãn, khung, nút) | `0x0894F7DC–0x08950000` | 9 tilemap, `ffta/gfx/banks_screens.json` |

## Bảng địa chỉ

Địa chỉ ở dạng ROM GBA (`0x08…`). Xếp gần theo địa chỉ đầu; các dòng của bản đồ thế giới và của cảnh đứng riêng. Địa chỉ cuối là byte ngay sau đối tượng, dấu ? là chưa biết. Cột Trống ngay trước là số byte giữa đối tượng này và vùng đã biết đứng trước nó, kèm phần trăm byte là 0x00 hoặc 0xFF (padding); phần còn lại là dữ liệu chưa nhận biết. Cột cuối là tệp tài liệu chứa chi tiết, trong `docs/formats/`.

| Nhóm | Đối tượng | Trống ngay trước (byte) | Địa chỉ đầu | Địa chỉ cuối | Số lượng | Liên kết lưu ở | Tài liệu |
|---|---|---|---|---|---|---|---|
| Mã | Mã máy (ARM/Thumb) cùng bảng nhỏ và hằng số xen kẽ | 0 | `0x08000000` | `0x0814BB24` | xấp xỉ: routine cuối đã biết ở 0x0814B768 | bảng và chuỗi trỏ vào mã; mã đọc bảng bằng hằng số ngay trong mã | code-map.md |
| Âm thanh | Bảng player | 0 | `0x0814BB24` | `0x0814BB48` |  |  | audio.md |
| Âm thanh | Bài hát | 0 | `0x0814BB48` | `0x0814CF48` | 640 × 8 | id bài trong script | audio.md |
| Cốt truyện | Độ dài lệnh của script kích hoạt (VM nhỏ) | 224 (66% là 0x00/0xFF) | `0x0836D5A4` | `0x0836D60A` | 17 × 6 | mã lệnh | scripts.md |
| Text | Con trỏ tới 27 bank ngoài kho | 110 (72% là 0x00/0xFF) | `0x0836D678` | `0x0836D6E4` | 27 × 4 | số bank | text.md |
| Đồ họa | Sprite đơn vị (con trỏ hành động) | 1.040 (91% là 0x00/0xFF) | `0x08390E44` | `0x08391224` | 248 bộ | job +7, unit đặc biệt +4; tile 0x0869B89C, khung 0x08852E7C, màu 0x08419D60 | graphics.md |
| Đồ họa | Số tile VRAM của bộ sprite | 0 | `0x08391224` | `0x08391414` | 248 × 2 | số bộ sprite | graphics.md |
| Thế giới | Danh sách mảnh bảng tên, bảng màu và vị trí ảnh tháng, tên địa điểm | 410 (29% là 0x00/0xFF) | `0x0839191C` | `0x08391E40` | rải trong khối này | main routine của world map | game-data.md |
| Thế giới | Bản đồ thế giới (bảng địa điểm) | 2 (100% là 0x00/0xFF) | `0x08391E40` | `0x08392098` | 20 × 30 | còn nhiều bảng khác theo ô và địa điểm | game-data.md |
| Thế giới | Đường đi giữa các ô | 0 | `0x083931B0` | `0x08393318` | 45 × 8 | con trỏ tới danh sách điểm dx, dy | game-data.md |
| Mã | Bảng CRC-32 | 0 | `0x08393318` | `0x08393718` | 256 × 4 |  | code-map.md |
| Đồ họa | Hình nhỏ của bộ sprite | 0 | `0x08393F0C` | `0x083940FC` | 248 × 2 | số bộ sprite; hình ở `0x083B5A5C` | graphics.md |
| Quy tắc | Hạng của 7 thẻ luật thêm (171..177) | 1.632 (44% là 0x00/0xFF) | `0x0839475C` | `0x08394778` | 7 × 4 | số thẻ | game-data.md |
| Kỹ năng | Bảng hàm của phép | 0 | `0x083947D8` | `0x08395398` | 341 + 35 × 8 byte | kỹ năng +0x14 (id hình động) | battle-engine.md |
| Kỹ năng | Phản ứng của mục tiêu: màu nháy, id hiệu ứng | 436 (38% là 0x00/0xFF) | `0x0839554C` | `0x083955A4` | 10 × 4 + 12 × 4 byte | `units.py` (trong `spells/numbers.tsv` và dữ liệu trình phát) | battle-engine.md |
| Kỹ năng | Phản ứng của mục tiêu: script | 0 | `0x08397A0C` | `0x083A67E0` | 37 × 20 byte, rời | `units.py` (trong `spells/numbers.tsv` và dữ liệu trình phát) | battle-engine.md |
| Kỹ năng | Bảng của các phép phát được: bảng nạp, vật thể, pose, bài nhạc, phản ứng (nhiều đoạn rời) | 0 | `0x08395670` | `0x083A6830` | 37.328 byte | bảng `0x083947D8`, hằng số trong routine; xuất ra `spells/` | battle-engine.md |
| Kỹ năng | Hình của các phép phát được: mô hình nền và sprite ghép mảnh (nhiều đoạn rời) | 1.188 (65% là 0x00/0xFF) | `0x088E9C0C` | `0x08901041` | 67.383 byte | bảng `0x083947D8`, hằng số trong routine; xuất ra `spells/` | battle-engine.md |
| Kỹ năng | Script màu và chuỗi blend của các phép phát được (nhiều đoạn rời) | 2 (100% là 0x00/0xFF) | `0x089406F8` | `0x0894DFA4` | 42.718 byte | bảng `0x083947D8`, hằng số trong routine; xuất ra `spells/` | battle-engine.md |
| Đồ họa | Bóng dưới chân nhân vật | 388 (41% là 0x00/0xFF) | `0x0869AAB4` | `0x0869AAD4` | 32 byte (1 tile) | `units.py` (trong `spells/numbers.tsv` và dữ liệu trình phát) | battle-engine.md |
| Thế giới | Ảnh tên địa điểm (A7) | 537 (58% là 0x00/0xFF) | `0x083AB42C` | ? | 30 địa điểm, rộng 5–9 tile | độ rộng 0x08391DE4, vị trí 0x08391E02 | graphics.md |
| Thế giới | Ảnh tên tháng (A7) | 1 (100% là 0x00/0xFF) | `0x083ACD68` | ? | 6 mục mỗi tháng | vị trí 0x0839195A | graphics.md |
| Đồ họa | Bảng màu của icon vật phẩm | 6 (33% là 0x00/0xFF) | `0x083C7FE8` | `0x083C83FC` | 522 × 2 | id vật phẩm | graphics.md |
| Đồ họa | Icon vật phẩm (A7) | 0 | `0x083C83FC` | ? | 522 | id vật phẩm; màu ở `0x0841A100` | graphics.md |
| Đồ họa | Icon giao diện: bảng màu, rồi kho hình (A7) | 887 (68% là 0x00/0xFF) | `0x083D3D18` | ? | 38 | hình ở `0x083D3D64` | graphics.md |
| Đồ họa | Chân dung | 926 (6% là 0x00/0xFF) | `0x083E105C` | ? | 103 | unit đặc biệt +0xB | graphics.md |
| Đồ họa | Màu của icon vật phẩm | 0 | `0x0841A100` | `0x0841A160` | 3 × 32 byte | bảng màu của icon | graphics.md |
| Cảnh | Màu của băng nhiệm vụ | 0 | `0x0841A260` | `0x0841A2A0` | 2 × 32 byte | hình ở `0x083C11BC` | scripts.md |
| Đồ họa | Bảng màu riêng của unit đặc biệt (3 bộ) | 192 (84% là 0x00/0xFF) | `0x0841A560` | `0x0841C620` | 3 × 87 × 32 byte | unit đặc biệt +8 | graphics.md |
| Bản đồ | Màu trời (32 dải, 160 dòng) | 440 (37% là 0x00/0xFF) | `0x08425104` | `0x08427A04` | 32 × 326 byte | bản ghi bản đồ +0x54 (ngày), +0x55 (đêm) | maps.md |
| Bản đồ | Bảng màu của bản đồ (2 bộ) | 0 | `0x08427A04` | `0x08431A59` | 2 × 158 mục, nén | bản ghi bản đồ +0x56 | maps.md |
| Text | Phông (glyph) | 6.359 (0% là 0x00/0xFF) | `0x08433330` | `0x084966B0` | 3.175 × 128 | mã glyph trong chuỗi; độ rộng ở 0x084966B0 | text.md |
| Text | 29 bank ngoài kho | 257 (0% là 0x00/0xFF) | `0x08497418` | `0x084EF394` | 29 bank, 3.399 tin nhắn | bảng 0x0836D678 hoặc hằng số trong mã | text.md |
| Text | Bank cấu hình | 0 | `0x084E8FD4` | ? | 11 tin nhắn | nằm trong vùng 29 bank | text.md |
| Nhân vật | Danh sách học: con trỏ theo tộc | 62 (39% là 0x00/0xFF) | `0x0851BA84` | `0x0851BAE4` | 24 × 4 | job +4 (tộc) | game-data.md |
| Nhân vật | Danh sách học: các mục | 0 | `0x0851BAE4` | `0x0851D0F4` | 700 × 8, 24 danh sách; giữa hai danh sách cuối có 48 byte chưa rõ | job +0x2E..+0x2F (mục đầu, cuối), dòng dạy của vật phẩm; mục giữ tên ("ui"), mô tả (bank 17 từ id 105, bank 19 từ 478) và kỹ năng | game-data.md |
| Nhân vật | Loại trang bị mặc được | 0 | `0x0851D0F4` | `0x0851D180` | 35 × 4 | job +0x2D | game-data.md |
| Nhân vật | Vật phẩm | 0 | `0x0851D180` | `0x08520080` | 376 × 0x20 | unit +8 (5 ô trang bị) | game-data.md |
| Nhân vật | Vật phẩm dạy job nào mục học nào | 0 | `0x08520080` | `0x08521214` | 225 × 20 | vật phẩm +0x1D; giữ job và số mục trong danh sách học | game-data.md |
| Nhân vật | Vật phẩm nhiệm vụ | 0 | `0x08521214` | `0x08521A14` | 128 × 16 | nhiệm vụ | game-data.md |
| Nhân vật | Job | 0 | `0x08521A14` | `0x085231A4` | 116 × 0x34 | unit +1; sprite +7, bảng màu +0xB | game-data.md |
| Text | Nội dung 9 bảng chuỗi | 240 (92% là 0x00/0xFF) | `0x0852336C` | `0x08569104` | nằm ngay trước từng bảng con trỏ, từng đoạn rời | bảng con trỏ chuỗi | text.md |
| Text | Chuỗi "units" | 0 | `0x08526680` | `0x08527244` | 753 | job, vật phẩm (id+123), luật (625+id), địa điểm (717+n) | text.md |
| Nhân vật | Nhóm lệnh của job | 0 | `0x08527244` | `0x0852736C` | 74 × 4 | job +0x10; tên "ui" | game-data.md |
| Nhân vật | Combo: sức mạnh, tầm, độ chính xác | 0 | `0x0852736C` | `0x085273F4` | 34 × 4 | `ref` loại 5 của danh sách học (1..33) | game-data.md |
| Nhân vật | Unit đặc biệt | 0 | `0x085273F4` | `0x0852790A` | 93 × 14 (id 2..94; code tính từ `0x085273D8`, hai id đầu là bảng combo) | unit trong trận +0 là id; job, sprite, chân dung nằm trong bản ghi | game-data.md |
| World map | Danh sách mục menu world map | 0 | `0x081499AC` | ? |  | `world/menus.tsv` | game-data.md |
| World map | Tiêu đề cửa sổ world map (bảng, hình) | 0 | `0x0836D6E4` | ? |  | `world/titles.tsv`, hình ở `0x083D5070` | game-data.md |
| World map | Chữ của menu thị trấn | 2 (100% là 0x00/0xFF) | `0x085668B0` | `0x08566A00` |  | `world/words.tsv` | game-data.md |
| World map | Chữ Rate, Rank, Cards ở tiệm đổi thẻ | 0 | `0x083937F8` | `0x08393808` | 4 con trỏ, tới chữ ở `0x083917D4..0x083917F9` | `world/cardlabels.tsv` | graphics.md |
| World map | Tile của quán rượu và tiệm đổi thẻ: bàn tay, mũi tên, chấm (`obj_small`); biển tên (`banner_tiles`); chữ tiêu đề, "Lv:", "R Info", "L Remove" (`banner_tiles_alt`); "A CANCEL" (`pub_prompt`) | 0 | `0x083A93AC` | `0x083AF710` | 4 gói nén rời: `0x083A93AC` (A7), `0x083AD5F8`, `0x083AEEA4`, `0x083AF504` (LZSS của game) | `screens/worldmap/` | graphics.md |
| World map | Biển TRADE ở tiệm đổi thẻ: kịch bản, khung hình | 22.812 (41% là 0x00/0xFF) | `0x0841CE18` | `0x08422894` | 9 bước ở đầu, 11 khung ở `0x08422764`; tile LZSS `0x083AF710` | `world/trade_sign.tsv`, `screens/worldmap/trade_sign` | graphics.md |
| World map | Tilemap cửa sổ Law | 2.048 (24% là 0x00/0xFF) | `0x08955EB8` | ? |  | `world/lawmaps.tsv`, con trỏ `0x08391D44..0x08391DE3` | game-data.md |
| World map | Trọng số điểm dispatch | 1.316 (13% là 0x00/0xFF) | `0x08527E2A` | `0x08527E3C` |  | `world/dispatch_weights.tsv` | game-data.md |
| World map | Tỉ lệ thành công theo grade | 0 | `0x08527E4E` | `0x08527E5F` |  | `world/dispatch_grades.tsv` | game-data.md |
| World map | Thưởng gil và AP theo grade | 260 (88% là 0x00/0xFF) | `0x08391B60` | `0x08391B74` |  | `world/dispatch_grades.tsv` | game-data.md |
| Thế giới | Phần thưởng kho báu theo kiểu ô xung quanh; kiểu vùng của địa điểm (`0x08391CA4`, 30 × 4) | 72 (53% là 0x00/0xFF) | `0x08391BBC` | `0x08391D1C` | 5 bảng rời | kiểu của các ô | game-data.md |
| Thế giới | Cơ sở trong thị trấn (quán rượu, cửa hàng, nhà tù...) | 0 | `0x08391D1C` | `0x08391D44` | 5 × 8 | địa điểm - 2 | game-data.md |
| Nhân vật | Điều kiện mở job | 0 | `0x085231A4` | `0x085231F4` | 20 × 4 | job +0x30; giữ {job, số kỹ năng} × 2 | game-data.md |
| World map | Khoá nghề của unit đi dispatch | 0 | `0x085231F4` | `0x0852324A` |  | `world/job_keys.tsv` | game-data.md |
| World map | Nhóm vật phẩm thưởng ngẫu nhiên | 0 | `0x08529494` | `0x085295D4` | 8 × 20 × 2 | nhiệm vụ +0x22, +0x24 (0xFFF1.., 0xFFFF) | game-data.md |
| World map | Message mô tả của địa điểm (HELP) | 410 (29% là 0x00/0xFF) | `0x0839191C` | `0x0839195A` |  | `world/place_help.tsv` | game-data.md |
| World map | Dải message id theo bank | 824 (55% là 0x00/0xFF) | `0x0836DA1C` | `0x0836DA6C` |  | `world/message_banks.tsv` | game-data.md |
| World map | Cửa sổ danh sách của quán rượu (7 loại × 16, từ loại 1) và hàng trên cùng theo số dòng | 194 (31% là 0x00/0xFF) | `0x08393890` | `0x08393918` | 8 × 16 + 8 | `world/pub_windows.tsv`, `pub_heights.tsv` | graphics.md |
| World map | Tile mũi tên L, R của trang nhiệm vụ (4 tile đầu) và các tile đi cùng | 42 (50% là 0x00/0xFF) | `0x083BE6B4` | `0x083BEAD4` | 33 tile | `0x0802B8E8`; sheet `worldmap/menu_arrows` | graphics.md |
| Quy tắc | Tuyển quân theo cấp clan | 0 | `0x08527E62` | `0x0852824A` | 100 × 10 |  | game-data.md |
| Quy tắc | Giảm giá, hàng mới và phí nhiệm vụ theo thị trấn | 1.166 (82% là 0x00/0xFF) | `0x085289E4` | `0x08528C24` | 6 × 96 (địa điểm 1..6; dòng 1 trống) | địa điểm | game-data.md |
| Quy tắc | Kho thẻ của người bán thẻ | 98 (1% là 0x00/0xFF) | `0x08528C86` | `0x08528E1C` | 7 × 58; cột 46..57 bằng 0, không được đọc | bộ luật (theo cờ cốt truyện); thẻ rút ra nằm ở save 0x2E64 | game-data.md |
| Quy tắc | Lịch luật | 0 | `0x08528E1C` | `0x08528F34` | 7 bộ × 20 ô | luật | game-data.md |
| Quy tắc | Luật | 0 | `0x08528F34` | `0x08529494` | 86 × 0x10 | lịch luật ngay trước đó | game-data.md |
| Nhân vật | Đồ mà Throw, Hurl ném | 0 | `0x085295D4` | `0x08529764` | 10 × 20 × 2 | `func_080D2F78`, gọi từ `0x080C278E` (kỹ năng 148, 211) | game-data.md |
| Quy tắc | Tuyển quân | 0 | `0x08529764` | `0x08529EE4` | 160 × 12 | theo cấp clan | game-data.md |
| Quy tắc | Job nhân vật gia nhập theo cốt truyện, tên generic đặt sẵn | 0 | `0x080D2512` | `0x080D289C` | hằng số trong mã (5 job, 6 tên) | `story_recruits.tsv`, `named_recruits.tsv` | game-data.md |
| Quy tắc | Số của clan: seed và bộ sinh số của New Game, tên generic, combo, cặp song sinh, unit mà `select_unit` bỏ qua, cờ truyện | 0 | `0x08002808` | `0x0812269E` | hằng số trong mã (11 đoạn rời, `clanrules.py`) | `clan/rules.tsv` | save.md |
| Quy tắc | Số trong các routine phép (số hạt, số bài nhạc, độ trễ, độ nâng hình) | 0 | `0x080DCA74` | `0x0811E9A6` | hằng số trong mã (424 lệnh rời) | `spells/numbers.tsv` | battle-engine.md |
| Quy tắc | Vị trí, pose và script palette mà player phép đọc thêm | 0 | `0x08149D10` | `0x08949238` | nhiều đoạn rời | `spells/numbers.tsv` | battle-engine.md |
| World map | Số của màn world map: khung hình, cờ menu, chỗ đặt nút/ngày tháng/biểu tượng, độ pha màu, camera, mảng đất, chữ menu thị trấn, ảnh biểu tượng nhiệm vụ, tiêu đề DAYS, ngày bang thứ năm rời đi | 0 | `0x08030F5A` | `0x080CF770` | hằng số trong mã (lệnh/literal rời) | `world/rules.tsv` | game-data.md |
| Quy tắc | Luật AI theo hiệu ứng (bảng nhảy trong mã) | 0 | `0x080C3624` | `0x080C3794` | 92 × 4 | routine của hiệu ứng, `ai/ai_rules.tsv` | battle-engine.md |
| Cảnh | Số của scene player: âm thanh, số khung hình và khoảng cách của các hiệu ứng `clip` | 0 | `0x080DF4E0` | `0x0812BB84` | hằng số trong mã (32 lệnh rời) | `scene/numbers.tsv` | scripts.md |
| Cảnh | Dữ liệu các hiệu ứng `clip` 20, 21, 23, 32, 50 (bảng nạp, vật thể, script palette, blend; nhiều đoạn rời) | 136 (62% là 0x00/0xFF) | `0x0839562C` | `0x0894DDDA` | `effectfiles.py` | `scene/effects/` | scripts.md |
| Cảnh | Đoạn phim Grimoire (`clip` 51): bảng nạp, mô hình sách, hình vẽ, màu, script (nhiều đoạn rời) | 0 | `0x083A7374` | `0x0894DF60` | nhiều đoạn rời | `scene/effects/` | scripts.md |
| Cốt truyện | Lệnh của script cảnh (độ dài, hàm) | 1.200 (87% là 0x00/0xFF) | `0x083A7EE4` | `0x083A8190` | 114 × 6 | mã lệnh | scripts.md |
| Quy tắc | Án phạt thẻ vàng: ước số, số thẻ, vật phẩm bị lấy | 18 (83% là 0x00/0xFF) | `0x083A8260` | `0x083A8284` | 4 mức | `laws/law_fines.tsv` | game-data.md |
| Cảnh | Trang danh sách người làm game | 168 (29% là 0x00/0xFF) | `0x083A832C` | ? |  | `{offset, size, tilemap}`; hình ở `0x08A1BEDC` | graphics.md |
| Quy tắc | Hướng đứng: độ lệch hướng, hệ số vị trí (toàn 0), số chia né tránh, cộng vào kháng trạng thái | 0 | `0x083A843C` | `0x083A844C` | 4 × 4 | `func_0812C700`, `func_0812C7F4`, `func_0812D1DC`; `stats/battle_numbers.tsv` | battle-engine.md |
| Kỹ năng | Hàm chọn đích, tỉ lệ trúng, sức mạnh | 896 (47% là 0x00/0xFF) | `0x083A8604` | `0x083A87B0` | 29 + 32 + 46 con trỏ | kỹ năng | game-data.md |
| Kỹ năng | Routine của hiệu ứng | 0 | `0x083A87B0` | `0x083A8C0C` | 93 × 12 | hiệu ứng kỹ năng | game-data.md |
| Quy tắc | Trạng thái mà luật xét | 48 (50% là 0x00/0xFF) | `0x083A8C3C` | `0x083A8C51` | 21 × 1 | `laws/law_status.tsv` | game-data.md |
| Cảnh | Dữ liệu các hiệu ứng `clip` 1..9, 30, 31 (bảng nạp, vật thể, script màu, blend, vị trí; nhiều đoạn rời) | 44 (59% là 0x00/0xFF) | `0x083A685C` | `0x0894CB02` | `effectfiles.py` | `scene/effects/` | scripts.md |
| Cảnh | Dữ liệu `clip` 10, 11 (bảng nạp, layout, blend, sóng, âm thanh; vị trí ở `0x08149F94`, mô hình `0x088F1B34`, script màu `0x0894C850`) | 24 (41% là 0x00/0xFF) | `0x083A6B24` | `0x083A6BDC` | nhiều đoạn rời | `scene/effects/descent/` | scripts.md |
| Trận đấu | Danh sách unit | 1.516 (24% là 0x00/0xFF) | `0x0852A4D0` | `0x0854BB30` | 442 danh sách × n × 0x30, liền nhau | không có id encounter; encounter trỏ tới | battles.md |
| Trận đấu | Danh sách ô xuất phát | 0 | `0x0854BB30` | `0x0854CD7C` | 691 danh sách (x, y), liền nhau | encounter trỏ tới, giữ độ dài | battles.md |
| Trận đấu | Encounter (bản ghi 1..442) | 0 | `0x0854CD7C` | `0x0855128C` | 442 × 0x28, đánh số từ 1 | con trỏ danh sách unit (+4) và số lượng (+0), map (+2), con trỏ ô xuất phát (+0x10..0x1C), độ dài (+0x0C..0x0F) | battles.md |
| Text | Chuỗi tên nhân vật | 0 | `0x085516D0` | `0x0855187C` | 107 | unit đặc biệt | text.md |
| Nhân vật | Kỹ năng | 0 | `0x0855187C` | `0x08553E70` | 347 × 0x1C | danh sách học theo chủng tộc | game-data.md |
| Nhân vật | Hiệu ứng kỹ năng | 0 | `0x08553E70` | `0x085541B4` | 209 × 4 | kỹ năng trỏ tới | game-data.md |
| Text | Chuỗi "ui" | 3 (100% là 0x00/0xFF) | `0x085567F0` | `0x085573EC` | 767 | kỹ năng +0 | text.md |
| World map | Tin đồn: tựa, quán rượu, điều kiện bắt đầu và kết thúc | 8 (100% là 0x00/0xFF) | `0x085573F4` | `0x085577F4` | 128 × 8 (dùng 1..127) | tựa ở `0x08557E98`, nội dung ở bảng tin nhắn 8; `world/rumors.tsv` | graphics.md |
| Text | Tựa tin đồn trong quán rượu | 1 (100% là 0x00/0xFF) | `0x08557E98` | `0x08558008` | 92 |  | text.md |
| Text | Chuỗi tên nhiệm vụ | 2 (100% là 0x00/0xFF) | `0x0855A64C` | `0x0855AE4C` | 512 | nhiệm vụ n | text.md |
| Trận đấu | Nhiệm vụ | 0 | `0x0855AE4C` | `0x08563A4C` | 512 × 0x46 | +0x45 → mục trận đấu | game-data.md |
| Trận đấu | Tỉ lệ gặp clan lang thang | 0 | `0x08563A50` | `0x08563A6E` | 30 × 1 | địa điểm | game-data.md |
| Trận đấu | Mục trận đấu | 0 | `0x08563A70` | `0x08564670` | 256 × 12 | +1 event, +2 encounter, +4 đội địch, +6 offer, +0 địa điểm | battles.md |
| Trận đấu | Offer | 0 | `0x08564670` | `0x085653F0` | 128 × 27 | mục trận đấu +6 trỏ tới | battles.md |
| Thế giới | Vùng bị tấn công: nhịp, số ngày, nhiệm vụ "Help" | 0 | `0x085653F0` | `0x0856588A` | 31 × 38 | địa điểm | game-data.md |
| Text | Chuỗi tên clan | 2 (100% là 0x00/0xFF) | `0x08565F14` | `0x08566114` | 128 |  | text.md |
| Text | Chuỗi khác (2) | 2 (100% là 0x00/0xFF) | `0x085668B0` | `0x08566A00` | 84 |  | text.md |
| Text | Chuỗi tên ngẫu nhiên | 0 | `0x085680DC` | `0x08568C30` | 725 |  | text.md |
| Text | Chuỗi khác (3) | 0 | `0x08569034` | `0x08569104` | 52 |  | text.md |
| Bản đồ | Bản đồ | 0 | `0x08569104` | `0x0856C8B4` | 162 × 0x58 | encounter +2 (đánh số từ 1) | maps.md |
| Thế giới | Bảng hoạt ảnh sprite bản đồ và bảng màu của chúng | 0 | `0x08950F4C` | `0x089555B8` | icon địa điểm, người đi, nút, lông vũ | walking task | graphics.md |
| Cốt truyện | Script cutscene | 92 (75% là 0x00/0xFF) | `0x089A5D54` | ? | 62 nhóm | thư mục event | scripts.md |
| Text | Hội thoại cốt truyện | 0 | `0x089C1484` | ? | 63 bank | script: id tin nhắn; bank từ thư mục event | text.md |
| Cốt truyện | Thư mục event | 528 (5% là 0x00/0xFF) | `0x08A19970` | ? | 4 B mỗi dòng | mục trận đấu +1; chứa group, script, bank | scripts.md |
| Cốt truyện | Đường đi ROM của cảnh | 0 | `0x08A19D18` | `0x08A1A908` | 210 đường | lệnh path_move, path_load | scripts.md |
| Cốt truyện | Script kích hoạt (VM nhỏ) | 0 | `0x08A1A908` | ? | 8 bank × 63, ~3,6 KB | chỉ số = nhóm event; cờ và biến | scripts.md |
| Mã | Code và dữ liệu chép lên IWRAM | 0 | `0x08A38A2C` | `0x08A3991C` | 3.824 byte | 0x08002768, 0x0808F74C; bảng con trỏ 0x0836D4B8, 0x0839401C | code-map.md |
| Hết ROM | (hết ROM 16 MiB) | ? | `0x09000000` | `0x09000000` |  |  |  |

Chưa rõ: mỗi bank ngoài kho phục vụ màn hình nào; các byte mã chưa giải trong bản ghi encounter (+0x23) và nhiệm vụ.
