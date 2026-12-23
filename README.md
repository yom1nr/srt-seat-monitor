# SRT Seat Monitor — Discord / GitHub Actions

ระบบส่วนตัวแบบอ่านอย่างเดียว ใช้ Python + Playwright อ่านหน้าค้นหาและหน้ารายการตู้ของ D-Ticket จาก GitHub Actions (ไม่ต้องเปิดคอม) แล้วส่ง Discord เฉพาะรายการที่เปิดให้เลือกใหม่ ไม่มีการจอง ออกตั๋ว เลือกที่นั่งจริง หรือเข้าคิว Waiting List

**สถานะ:** ตรวจสอบโครงสร้างหน้าเว็บจริงเมื่อ 23 ธันวาคม 2569 พบปุ่มที่เปิดให้เลือกตู้มี class `js-choose-train-coach` ขณะที่ตัวอย่างขบวน 23 ที่เต็มแสดงปุ่มเลือกที่ไม่มี class นี้และมี Waiting List แทน. ยังไม่ได้ยืนยันว่า Playwright headless บน GitHub Actions เข้าถึง D-Ticket ได้ จึงต้องทดสอบ dry-run ก่อนเปิดตาราง. ไม่รับประกันจำนวนที่นั่งที่เหลือหรือที่นั่งติดกัน และห้ามข้าม CAPTCHA/ข้อจำกัดเว็บไซต์. ตรวจสอบว่าได้รับอนุญาตให้เฝ้าดูอัตโนมัติก่อนเปิดใช้จริง หากถูกปฏิเสธหรือรูปแบบหน้าเปลี่ยน ระบบหยุดรอบนั้น ไม่พยายามหลบเลี่ยง.

## 1. สร้าง Discord Webhook

1. เข้า Discord เปิด Server ส่วนตัวและช่องข้อความ เช่น `#rail-alert`
2. Edit Channel → Integrations → Webhooks → New Webhook
3. ตั้งชื่อ SRT Seat Monitor แล้ว Copy Webhook URL
4. URL เป็นความลับ: ห้ามโพสต์ลงแชตหรือ commit ไป GitHub

## 2. สร้าง repository

แตก ZIP แล้วสร้าง GitHub repository ใหม่ชื่อ `srt-seat-monitor` แบบ Public เพื่อใช้ standard GitHub-hosted runner แบบฟรีตามนโยบายปัจจุบันของ GitHub. ไม่เปิด billing เพิ่ม/ไม่ใช้ paid runner. โค้ดเป็นสาธารณะและคนอื่นอาจเห็น Actions logs; อย่าใส่ข้อมูลส่วนตัวในโค้ด. ถ้าต้องการ Private ต้องตรวจสอบโควตาฟรีและปิดการใช้จ่ายเกินโควตาเอง.

อัปโหลดไฟล์ทั้งชุด (รวมโฟลเดอร์ซ่อน `.github/workflows`) ไป branch main. สามารถใช้ GitHub.com บนมือถือได้: หากอัปโหลดโฟลเดอร์ซ่อนไม่ได้ ให้ Create new file แล้วกรอก path `.github/workflows/monitor.yml` จากนั้นคัดลอกเนื้อหา.

## 3. ตั้ง Secrets บน GitHub

Settings → Secrets and variables → Actions → Secrets → New repository secret

- `DISCORD_WEBHOOK_URL`: URL ที่คัดลอกจาก Discord (ห้ามเผยแพร่)
- `WATCH_CONFIG`: JSON เช่นด้านล่างนี้ (ใส่ข้อมูลจริงของคุณใน secret เท่านั้น; ตัวอย่างใช้ชื่อสถานีสมมติ)

```json
{
  "origins": ["ต้นทางที่ 1", "ต้นทางที่ 2"],
  "destination": "ปลายทาง",
  "date": "2026-12-26",
  "passengers": 2,
  "classes": [1, 2],
  "trains": []
}
```

- ใช้ชื่อสถานีให้ตรงกับ D-Ticket, เช่น `นครราชสีมา`.
- date ใช้ ค.ศ. YYYY-MM-DD
- trains ว่าง = ทุกขบวนที่พบ, หรือระบุ `["23","21"]`.
- ตรวจได้สูงสุด 2 สถานีต้นทางต่อรอบ. ชั้น 1/2 และตู้ทั่วไปเท่านั้นโดยค่าเริ่มต้น (ไม่รวมชั้น 3 หรือตู้จำกัดสิทธิ์ที่ระบุ).
- ไม่บันทึกชื่อเส้นทางหรือข้อมูลส่วนตัวลง logs; state cache เก็บเฉพาะ HMAC ที่คำนวณด้วย secret ไม่บันทึก URL หรือชื่อเส้นทางดิบ.

## 4. ทดสอบก่อนเปิดระบบ

Actions → SRT Seat Monitor → Run workflow

1. เลือก `test-webhook` แล้วกด Run workflow: ต้องมีข้อความทดสอบเข้า Discord
2. เลือก `dry-run` แล้ว Run workflow: ตรวจหน้า D-Ticket จริงโดยไม่ส่งแจ้งเตือนและไม่เปลี่ยน state; ดู log “Route 1: ... selectable coach options”.
3. ถ้า check failed/unknown ไม่ใช่ที่นั่งเต็ม: หยุดเปิดใช้งาน และตรวจสอบข้อจำกัดหรือการเปลี่ยนแปลงหน้าเว็บก่อน
4. ถ้าทดสอบผ่านและได้รับอนุญาตแล้ว เลือก `monitor` สักรอบ จะส่งเฉพาะตู้ที่เปิดให้เลือก

## 5. เปิด/หยุดตารางอัตโนมัติ

Settings → Secrets and variables → Actions → Variables → New repository variable

- Name: `MONITOR_ENABLED`
- Value: `true`

ตรวจทุก 15 นาทีโดยประมาณ (นาที 7,22,37,52). การตั้งเวลาของ GitHub อาจล่าช้า/ข้ามรอบได้ ไม่ใช่ realtime. ค่าใช้จ่ายของ standard runner ใน repo Public ตามเงื่อนไข GitHub ปัจจุบันเป็นศูนย์; ไม่รับประกันนโยบายในอนาคต. หยุดได้โดยเปลี่ยน variable เป็น `false` หรือ Disable workflow; หลังวันเดินทางจะไม่ส่งคำขอ D-Ticket อีก แต่ควรปิด workflow ด้วย. GitHub อาจปิด schedule อัตโนมัติเมื่อ public repo ไม่มี activity 60 วัน.

## ข้อจำกัด

- ตรวจการเปิดปุ่มเลือกตู้สำหรับจำนวน 2 คน ไม่อ่านแผนผังหรือกดจอง จึงไม่ยืนยันเลขที่นั่ง จำนวนที่เหลือจริงหรือว่าที่นั่งติดกัน
- ถ้าผลผิดรูปแบบ ไม่ตอบสนอง หรือการค้นหาถูกปฏิเสธ ระบบไม่ตีความเป็นเต็ม และไม่แจ้งที่นั่งว่างโดยเดา
- การแจ้งเตือนซ้ำถูกลดด้วย state cache ข้ามรอบ ถ้า cache สูญหาย/หมดอายุอาจแจ้งซ้ำหนึ่งรอบ
- ไม่เปิดใช้งานอัตโนมัติจนกว่าจะตั้ง variable เอง
- ไม่มีการทดสอบ Discord จริงจนกว่าผู้ใช้จะสร้าง webhook และกำหนด secret.

อ้างอิง: [D-Ticket](https://dticket.railway.co.th) • [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions) • [Workflow schedule](https://docs.github.com/en/actions/using-workflows/events-that-trigger-workflows#schedule) • [Discord webhook](https://support.discord.com/hc/en-us/articles/228383668-Intro-to-Webhooks)

## การทดสอบ unit test ในเครื่อง (ไม่จำเป็นสำหรับการใช้งานบน Cloud)

`python -m unittest discover -s tests -v`
