# ญาณดาว (YANDOW AI) — ศาสตร์แห่งดวงดาว เข้าใจชะตาชีวิต

ระบบที่ปรึกษาโหราศาสตร์ไทยอัจฉริยะบน **LINE OA** ผสานการคำนวณ **3 ศาสตร์ไทยแท้** ด้วยโค้ดแม่นยำ 100% (Cleanroom IP) และตีความอย่างสุภาพเข้าใจง่ายด้วย **Gemini AI**

## จุดเด่นของระบบ
- **3-Astrology Deterministic Engine**:
  1. **เลข 7 ตัว 9 ฐาน** (35 ภพ + ฐานกำลังพระเคราะห์ + กาลโยค + ฤกษ์สะดวก) บนปฏิทินจันทรคติ 151 ปี และเวลาพระอาทิตย์ขึ้นจริง พ.ศ. 2460–2610
  2. **พรหมชาติ** (วงล้อ 12 เรือนตามเพศ + มหาทักษาเดิม/จร + พระเสวยอายุ & พระแทรกรอบ 108 ปี)
  3. **โหราศาสตร์ไทยจักราศี ระบบลาหิรี / นิรายนะ** (`pyswisseph` + พิกัด 77 จังหวัดไทย + รองรับเคสไม่ทราบเวลาเกิด)
- **ที่ปรึกษาสุภาพ + Safety Guardrails**: ตรวจจับข้อความวิกฤตสุขภาพจิต (ส่งต่อสายด่วน 1323), ปฏิเสธฤกษ์ผ่าคลอด/พิธีใหญ่ และไม่ใบ้หวย **ก่อนหักเครดิตเสมอ**
- **Multi-Profile & 2-Layer Memory**: ผูกดวงครอบครัวได้สูงสุด 5 โปรไฟล์ต่อบัญชี LINE, ระบุชื่อเจ้าของดวงทุกครั้งที่ตอบ, และจำบริบทเก่าแยกตามโปรไฟล์
- **Dynamic PromptPay QR + EasySlip + สลับบัญชีรับโอนฝั่ง Back-end**: สร้าง QR ฝังยอดเป๊ะฟรี, กันโกงสลิป 4 ชั้น, และเปลี่ยนบัญชีรับโอนสดจากหน้า `/admin` ได้ทันทีโดยไม่กระทบออเดอร์ที่โอนค้างอยู่ (Order Snapshot)

---

## วิธีรันทดสอบบนเครื่อง (Windows PowerShell)

1. คัดลอก `.env.example` เป็น `.env` (ช่วงทดสอบบนเครื่องยังไม่ต้องใส่คีย์ก็ได้ครับ)
2. รันเซิร์ฟเวอร์ FastAPI:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn yandow.api.app:app --reload --port 8000
   ```
3. เปิดทดลองใช้งานในเบราว์เซอร์:
   - **หน้า LINE LIFF (4 หน้าลูกค้า)**: `http://localhost:8000/liff`
   - **หน้า Admin Back-end (สลับบัญชีรับโอน & อนุมัติสลิป)**: `http://localhost:8000/admin` (รหัสเริ่มต้นในโหมด Dev: `dev-admin-key`)
   - **API Docs (Swagger)**: `http://localhost:8000/docs`

## รันชุดทดสอบทั้งหมด (Automated Test Suite)
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## การขึ้นระบบจริง (Supabase + Google Cloud Run)
1. สร้างโปรเจกต์บน **Supabase** (Region: Singapore) แล้วรันสคริปต์ `yandow/db/migrations/001_initial_schema.sql` ใน SQL Editor
2. Deploy ขึ้น **Google Cloud Run**:
   ```bash
   gcloud run deploy yandow-ai --source . --region asia-southeast1 --allow-unauthenticated --memory 1Gi
   ```
3. ตั้งค่า Environment Variables ใน Cloud Run ตาม `.env.example` (ใส่ `PUBLIC_BASE_URL` เป็น URL ของ Cloud Run)
4. ตั้งค่า **LINE Developers**:
   - Webhook URL: `https://<your-cloud-run-url>/webhook/line`
   - LIFF Endpoint URL: `https://<your-cloud-run-url>/liff`
5. เข้าหน้า `https://<your-cloud-run-url>/admin` เพื่อเพิ่มและกดเปิดใช้งานบัญชีพร้อมเพย์รับโอนหลัก
