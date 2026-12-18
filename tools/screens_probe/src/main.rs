//! screens_probe ROM OUTDIR --frames N [--sav F] [--input F] [--dump N]...
//!               [--trace FROM:TO] [--poke FRAME:ADDR:BYTE]...
//! At each --dump frame writes vram/pal/oam/io/ewram/iwram .bin and a .ppm.
//! With --trace, logs graphics loader calls, BIOS copies/decompressions and
//! DMA3 setups to OUTDIR/trace.txt.
use gba_core::{Bus, Machine};
use std::io::Write;

const HOOKS: [(u32, &str); 5] = [
    (0x0800543C, "lzss"),      // (dest, src)
    (0x08000ADC, "qdma"),      // (node, src, dst, n)
    (0x0814186C, "vcopy"),     // (src, dst, n)
    (0x080051C4, "a7dec"),     // (entry, codebook)
    (0x08005318, "a7ext"),     // (a7, dest, first, n)
];

fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect();
    let (rom, out) = (std::fs::read(&a[0]).expect("rom"), a[1].clone());
    std::fs::create_dir_all(&out).unwrap();
    let mut frames = 600u64;
    let mut dumps: Vec<u64> = vec![];
    let mut input: Vec<(u64, u16)> = vec![];
    let mut sav = None;
    let mut trace: Option<(u64, u64)> = None;
    let mut pokes: Vec<(u64, u32, u8)> = vec![];
    let mut i = 2;
    while i < a.len() {
        let v = &a[i + 1];
        match a[i].as_str() {
            "--frames" => frames = v.parse().unwrap(),
            "--dump" => dumps.push(v.parse().unwrap()),
            "--sav" => sav = Some(std::fs::read(v).expect("sav")),
            "--input" => {
                for l in std::fs::read_to_string(v).expect("input").lines().skip(1) {
                    if let Some((f, k)) = l.trim().split_once(' ') {
                        input.push((f.parse().unwrap(), u16::from_str_radix(k, 16).unwrap()));
                    }
                }
                input.sort();
            }
            "--trace" => {
                let (x, y) = v.split_once(':').unwrap();
                trace = Some((x.parse().unwrap(), y.parse().unwrap()));
            }
            "--poke" => {
                let p: Vec<&str> = v.split(':').collect();
                pokes.push((
                    p[0].parse().unwrap(),
                    u32::from_str_radix(p[1], 16).unwrap(),
                    u8::from_str_radix(p[2], 16).unwrap(),
                ));
            }
            x => panic!("unknown argument {x}"),
        }
        i += 2;
    }
    let mut m = Machine::new(rom);
    m.bus.keys = 0x3FF;
    if let Some(s) = &sav {
        m.bus.load_save_data(s);
    }
    let mut log = std::io::BufWriter::new(std::fs::File::create(format!("{out}/trace.txt")).unwrap());
    let mut last_dma = [0u8; 12];
    while m.bus.frames < frames {
        let f = m.bus.frames;
        let k = input.partition_point(|&(g, _)| g <= f);
        m.bus.keys = if k == 0 { 0x3FF } else { input[k - 1].1 };
        for &(g, ad, b) in &pokes {
            if g == f {
                m.bus.write8(ad, b);
            }
        }
        if trace.is_some_and(|(x, y)| f >= x && f <= y) {
            m.bus.frame_ready = false;
            let mut steps = 0u64;
            while !m.bus.frame_ready && steps < 5_000_000 {
                let pc = m.cpu.regs[15];
                if m.cpu.thumb() && !m.bus.halted {
                    let r = m.cpu.regs;
                    if let Some(h) = HOOKS.iter().find(|h| h.0 == pc) {
                        writeln!(log, "{f} {} r0={:08x} r1={:08x} r2={:08x} r3={:08x} lr={:08x}",
                                 h.1, r[0], r[1], r[2], r[3], r[14]).unwrap();
                    }
                    if (0x08000000..0x09000000).contains(&pc) {
                        let op = m.bus.read16(pc);
                        if matches!(op, 0xDF0B | 0xDF0C | 0xDF11 | 0xDF12 | 0xDF14 | 0xDF15) {
                            writeln!(log, "{f} swi{:02x} r0={:08x} r1={:08x} r2={:08x} pc={pc:08x} lr={:08x}",
                                     op & 0xFF, r[0], r[1], r[2], r[14]).unwrap();
                        }
                    }
                }
                m.step();
                if m.bus.io[0xD4..0xE0] != last_dma {
                    last_dma.copy_from_slice(&m.bus.io[0xD4..0xE0]);
                    let w = |o: usize| u32::from_le_bytes(last_dma[o..o + 4].try_into().unwrap());
                    writeln!(log, "{f} dma3 src={:08x} dst={:08x} cnt={:08x} pc={pc:08x}", w(0), w(4), w(8)).unwrap();
                }
                steps += 1;
            }
        } else {
            m.run_frame(5_000_000);
        }
        let n = m.bus.frames;
        if dumps.contains(&n) || n == frames {
            let put = |name: &str, d: &[u8]| std::fs::write(format!("{out}/{n}_{name}.bin"), d).unwrap();
            put("vram", &m.bus.vram);
            put("pal", &m.bus.palette);
            put("oam", &m.bus.oam);
            put("io", &m.bus.io);
            put("ewram", &m.bus.ewram);
            put("iwram", &m.bus.iwram);
            let mut ppm = b"P6\n240 160\n255\n".to_vec();
            for &p in &m.bus.framebuffer {
                for c in [p & 31, (p >> 5) & 31, (p >> 10) & 31] {
                    ppm.push((c << 3 | c >> 2) as u8);
                }
            }
            std::fs::write(format!("{out}/{n}.ppm"), ppm).unwrap();
        }
    }
    println!("frames {} pc {:08x} unhandled_swis {}", m.bus.frames, m.cpu.regs[15], m.bus.unhandled_swis);
}
