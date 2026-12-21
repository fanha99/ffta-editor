# Phần mềm mod: cấu trúc và cách chạy

Bản thảo để trao đổi, 2026-12-19. **Đã có:** workspace, extract, theo dõi thay
đổi, build, `.fftamod` ([workspace.md](../workspace.md#fftamod)). **Chưa có:** UI.

## 1. Ba loại file

| | Là gì | Ai dùng | Chứa gì |
|---|---|---|---|
| **Workspace** (thư mục) | nơi làm việc | người mod | toàn bộ asset đã extract, sửa thoải mái |
| **`.fftamod`** (zip) | file save, gửi cho người mod khác | người mod | chỉ phần đã sửa |
| **`.bps` / `.ips`** | file phát hành | người chơi | kết quả build |

ROM gốc (USA, đúng SHA-1) luôn do người dùng tự cung cấp và không bao giờ bị ghi.

```
ROM gốc ──extract──> Workspace ──sửa (UI hoặc editor ngoài)──┐
                        ▲                                    │
                        │ mở                        save     ▼
                     .fftamod <──── so với ROM gốc ──── Workspace
                                                             │ build
                                                             ▼
                                                        .bps / .ips
```

## 2. Workspace

```
MyMod/
  mod.json            tên, tác giả, phiên bản, SHA-1 ROM, phiên bản định dạng
  stats/*.tsv         job, ability, item, mission, unit đặc biệt, tuyển quân
  laws/*.tsv
  world/*.tsv         bản đồ thế giới
  battles/*.tsv       trận nào diễn ra khi nào
  ai/*.tsv
  spells/             palettes.tsv, tiles/*.png
  dialogue.txt
  scripts.txt         script cutscene
  portraits/*.png
  screens/*.png       menu, title, world map
  maps/<tên>/         mỗi map mới một thư mục (đã có: mapdata.py)
  sprites/<tên>/      mỗi bộ sprite một thư mục (đã có: spritewrite.py)
  new_battles.json    mission mới
  music/              *.mid, *.wav
```

Đây đúng là các định dạng mà tool hiện tại **đã đọc và ghi**. `assets/` do
`extract_all` sinh ra thì khác: chủ yếu là ảnh và JSON để xem, không đóng gói
ngược lại được.

## 3. Sửa trực tiếp file, không qua UI, có đóng gói được không?

**Được.** File trên đĩa là dữ liệu thật, UI chỉ là một cách sửa chúng. Lúc save
hoặc build, phần mềm đọc lại thư mục và so với ROM gốc, không cần biết ai đã sửa.

Đã thử trên tool hiện tại:

| Đầu vào | Số byte ROM thay đổi |
|---|---|
| dump toàn bộ, không sửa gì, rồi build | 0 |
| file `jobs.tsv` chỉ có 1 dòng, 1 cột, giá trị mới | 1 |
| file script chỉ có 1 khối không sửa | 0 |
| file thoại chỉ có 1 câu cốt truyện, viết dài thêm | build được |

Vậy file chỉ chứa phần đã sửa vẫn build được, và đó chính là nội dung `.fftamod`.

Quy tắc khi sửa tay:

- TSV: giữ dòng tiêu đề và cột `id`. **Xoá một dòng không xoá dữ liệu**, chỉ có
  nghĩa là "không đổi". Muốn hoàn tác thì ghi lại giá trị cũ hoặc xoá dòng đó.
- `dialogue.txt`: giữ nguyên dòng `[...]`. Một số câu (ví dụ nhóm `config`)
  không được đổi độ dài, build sẽ từ chối.
- PNG: giữ dạng indexed, giữ palette, giữ kích thước (trừ portrait và sprite).
- Giá trị sai bị từ chối lúc build, kèm tên file và số dòng (TSV).

## 3b. Quản lý phần đã sửa; xoá và thay asset

Workspace là bản lưu chính. Phần mềm không theo dõi thao tác, mà so từng file với
bản extract sạch từ ROM, nên sửa bằng gì cũng nhận ra. Mỗi file có một trạng thái:

| Trạng thái | Nghĩa | Khi build / save |
|---|---|---|
| không đổi | giống ROM | bỏ qua |
| đã sửa | khác ROM | ghi phần khác |
| mới | map, sprite, mission, nhạc thêm vào | ghi nguyên file |
| thiếu | có trong ROM, không còn trong workspace | coi như không đổi; UI cho khôi phục |
| lạ | tên phần mềm không nhận ra | **cảnh báo**, vì sẽ bị bỏ qua |

Hiện tại tool bỏ qua im lặng phần lớn file lạ (ví dụ portrait bị đổi tên), nên
cảnh báo này phải viết thêm.

**Xoá hoặc thay asset gốc.** Game gọi asset theo số thứ tự trong bảng, nên xoá
file không xoá được gì trong game, và xoá hẳn một ô trong bảng sẽ làm hỏng chỗ
đang gọi nó. Có ba cách làm đúng:

- **Thay:** sửa đè file (cùng id). Mọi chỗ đang dùng id đó đổi theo.
- **Thêm rồi trỏ sang:** tạo asset mới, cho job, encounter hoặc script dùng nó,
  bản cũ vẫn nằm đó.
- **Bỏ khỏi game:** gỡ chỗ gọi (ví dụ không cho mission xuất hiện nữa). Đây là
  một thao tác trên UI, ghi vào dữ liệu, không phải xoá file.

Asset gốc không dùng nữa vẫn chiếm chỗ trong ROM. Thu hồi chỗ đó chưa được hỗ
trợ; vùng trống cho nội dung mới còn khoảng 5,6 MB.

## 4. Bên trong `.fftamod`

Một file zip, cùng tên thư mục như workspace, nhưng chỉ có phần khác ROM gốc:

| Loại | Lưu gì |
|---|---|
| TSV | chỉ dòng đã đổi hoặc thêm (đủ cột) |
| `dialogue.txt`, `scripts.txt` | cả khối nào có đổi |
| PNG | cả ảnh nào có đổi |
| map, sprite, mission, nhạc | nguyên thư mục hoặc file (là nội dung thêm mới) |

`mod.json`:

```json
{"format": 1, "name": "My Campaign", "version": "0.1", "author": "",
 "rom_sha1": "4ac05441f4de70a4ec3dd932116346c61b8783d9",
 "campaign": {"encounter_maps": {"30": 163}}, "removed": []}
```

- **Mở** `.fftamod`: extract mới từ ROM, chép đè phần trong file lên, rồi xoá
  các file ghi trong `removed`.
- **File bị xoá:** lúc save, so danh sách file của bản gốc với workspace; file
  thiếu được ghi vào `removed` trong `mod.json`. Build vẫn dùng bản trong ROM.
- **Save**: so với bản gốc giữ trong `.ffta/original`, ghi phần khác.
- Khối script và ảnh đã sửa vẫn mang một phần dữ liệu gốc của game. Ít hơn nhiều
  so với full dump, nhưng không phải bằng không.

## 5. Phần mềm chạy thế nào

1. Lần đầu: chọn ROM, kiểm tra SHA-1.
2. Tạo workspace mới, hoặc mở workspace hay `.fftamod` có sẵn.
3. Sửa trên UI (web chạy local) hoặc bằng editor ngoài. UI đọc lại file khi file
   đổi trên đĩa, để hai bên không ghi đè lẫn nhau.
4. **Check**: build trong bộ nhớ, liệt kê lỗi và cảnh báo (**đã có**: từ chối hai
   bước cùng ghi một byte, cảnh báo script gọi unit không tồn tại).
5. **Export** `.bps` (mặc định) hoặc `.ips`. **Test** bằng emulator.

## 6. Còn thiếu

| Việc | Ghi chú |
|---|---|
| UI | |
| BPS writer dùng lệnh copy từ ROM gốc | để patch mang ít dữ liệu gốc |
| Đóng gói thành một file chạy | người dùng không phải cài Python |

## 6b. Bản UI đầu tiên

`ffta/ui/`: khung chính, tạo/mở workspace và `.fftamod`, năm bảng
`stats/*.tsv` (job, kỹ năng, vật phẩm, unit riêng, nhiệm vụ), thoại (`dialogue.txt`), chân dung, Kiểm tra, Chơi
thử, Xuất patch, VI/EN. UI chỉ gọi `ffta.workspace`; không đổi cách đọc, ghi ROM.

Mọi trang: ô tìm, nút **Mới…** và **Nhân đôi**, ba danh sách **Gốc**, **Của bạn**
(đã thêm) và **Đã sửa** (mục gốc bị sửa); trang không thêm được không có **Của
bạn**. Thêm được: nhiệm vụ, trận đấu, cảnh, job, unit riêng, kỹ năng, vật phẩm,
bản đồ, bộ tile, câu thoại cốt truyện (số tiếp theo của bank; chỉ xoá câu cuối
và chưa cảnh nào dùng), sprite nhân vật (bản chép vào set 112, 117, 186,
248..255, ghi vào `mod.json` `"campaign"."sprites"`; chỉ xoá set mới nhất; chưa
boot). Không thêm được: tên thành viên clan (bảng 725 dòng cố định, cần sửa code
game), chân dung (tool chỉ thay 103 hình có sẵn). Loại có nhiều cách tạo (nhiệm vụ, bản đồ) hỏi bằng form
(`newform.py`). Menu trái: Nhiệm vụ & trận đấu, Cốt truyện, Nhân vật, Kỹ năng &
vật phẩm, Bản đồ, Luật & AI, Giao diện & âm thanh.

Danh sách của bạn trong mục **Nhiệm vụ** (`quests.py`, `questpage.py`, `mapview.py`) ghi
`new_battles.json`: thêm, nhân đôi, xoá trận đấu và việc cử người; tên, mô tả,
nơi nhận, thưởng; bản đồ, ô ra trận, quân địch đặt bằng cách bấm lên hình bản
đồ; bốn kiểu kết thúc. Cảnh và script của trận là của nhiệm vụ được chép.
Hình bản đồ là map gốc (chưa vẽ phần sửa trong `maps/`). Một trận viết như
cửa sổ viết đã boot và thắng được (`newbattle_test.py --boot`).

Trang **Trận đấu** (`shipped.py`, `shippedpage.py`) sửa trận có sẵn trên hình
bản đồ, ghi `units/units.tsv` và `battles/encounters.tsv`: đổi map, ô đặt quân,
số người ra trận; vị trí, job, cấp, hướng của unit; thêm unit (chép unit đang
xem) và bỏ unit đã thêm. Ô đặt quân chỉ bớt được, không thêm quá số gốc; unit
gốc không bỏ được. Đã boot trận mở màn: cấp mới và unit thêm có hiệu lực (unit thêm đứng đúng ô
đã đặt); đổi vị trí 9 unit gốc không đổi gì vì cảnh mở màn tự đặt chúng. Ô
đặt quân và các trận khác chưa boot. Trang cảnh báo trận nào cảnh tự đặt
unit hoặc tự nạp map (đọc từ script).

Ba trang **Luật**, **Lịch luật**, **Án phạt** (`lawdata.py`, `lawspage.py`) ghi `laws/law_table.tsv`,
`law_sets.tsv`, `law_fines.tsv`: điều cấm và đối tượng (đổi điều cấm thì đối
tượng về 0), phạt, hạng, thẻ; lịch 7 bộ x 20 ngày; bốn bậc án phạt. Kho thẻ,
hạng antilaw card, danh sách trạng thái và judge vẫn sửa trong file. Lịch sửa từ
cửa sổ đã boot (danh sách Luật đổi theo); án phạt chưa.

Danh sách của bạn trong mục **Cảnh** (`scenedata.py`, `scenepage.py`) ghi `scenes/*.json`: danh sách
bước (thoại, đặt, đi, gỡ, quay mặt, camera, chờ, nhạc, lệnh script bất kỳ), bấm
ô để đặt nhân vật; nhiệm vụ trận chọn cảnh mở màn. Lệnh lạ được giữ nguyên.
Một trận có cảnh viết kiểu này đã boot và thắng được (`newbattle_test.py --boot`).

Danh sách gốc của mục **Cảnh** (`gamescenes.py`) sửa các khối trong `scripts.txt`: mỗi
dòng có nút Sửa mở form của riêng dòng đó (`commands.py`: chọn lệnh trong danh
sách, mỗi tham số một ô, nhân vật chọn theo tên, ô trên bản đồ bấm để chọn);
thêm (cũng bằng form), chuyển, bỏ. Câu thoại chỉ chọn theo số, chữ sửa ở trang
Thoại; câu mới được nối vào bank thoại của cảnh (`dialogue.txt`) với chữ giữ
chỗ. Lệnh không dịch được bị từ chối; mỗi thay đổi là một bước hoàn
tác; “Trả về như gốc” lấy lại kịch bản gốc (câu thoại đã thêm vẫn nằm trong
`dialogue.txt`).

Trang **AI** (`aidata.py`, `aipage.py`) ghi `ai/*.tsv`: luật của 92 hiệu ứng
(chấm giống hiệu ứng nào, số ngẫu nhiên, trạng thái được xét). Chưa thấy bản sửa
trong trận.

Trang **Bản đồ thế giới** (`worlddata.py`, `worldpage.py`) ghi `world/*.tsv`: địa
điểm, thị trấn, clan. Vị trí, đường đi, kho báu và thẻ sửa trong file.

Trang **Bản đồ** (`mapsdata.py`, `mapspage.py`) ghi `maps/newNN/`: chép map gốc
hoặc tạo từ ảnh PNG, tô độ cao và cờ địa hình từng ô; chỉ bỏ được map thêm cuối
cùng. Hình nền vẽ bằng editor ngoài: hai nút xuất map sang
`build/tiled/<thư mục>/map.tmx` rồi nhập lại (bản xuất cũ và map trước khi nhập
được giữ trong `build/removed/`). Map có địa hình sửa từ cửa sổ chưa boot thử.

Trang **Bộ tile bản đồ** (`tilesetpage.py`, `field/tilesets.py`): liệt kê bộ
tile của game và ảnh thêm vào (`tilesets/tNN.png`), tạo map trống từ một bộ;
trang Bản đồ cũng có danh sách chọn bộ tile để tạo map.
Xem riêng lớp đất, lớp vật thể và bộ tile theo bảng màu; chọn dải màu trời ngày
và đêm (`"sky"` trong `map.json`; đã boot khi đặt ngày và đêm cùng một số); mở trận gốc đang dùng
map.

Các trang **Màn hình**, **Hình world map**, **Sprite nhân vật**, **Hình phép**,
**Bài nhạc** (`mediadata.py`, `mediapage.py`) xem file và thay bằng file của người dùng (PNG cùng kích thước,
MIDI); không sửa trong cửa sổ.

**Thêm bản ghi:** bảng unit riêng, job, kỹ năng và vật phẩm có nút thêm (chép
dòng đang xem, chọn tên) và bỏ (chỉ dòng thêm cuối cùng, khi không file nào
dùng). Giới hạn và phần vá code:
[game-data](../formats/game-data.md#new-jobs-items-and-abilities). Job mới chỉ
cho địch và unit riêng; kỹ năng mới học qua `learn.tsv` (chưa có trang trong cửa
sổ); vật phẩm mới tối đa 12.

Chưa có: vẽ tile trong cửa sổ, cảnh không đi kèm
trận, xem trước thoại bằng font game.

## 7. Đã chốt

1. Workspace được đặt dưới git ([workspace.md](../workspace.md#git)).
2. Gộp hai `.fftamod`: để sau.
3. Đuôi file save: `.fftamod`.
4. UI song ngữ Anh và Việt.

5. Tên phần mềm: **FFTA Editor**.

6. UI là app desktop Python + Qt (PySide6), thay cho web ở mục 5.
