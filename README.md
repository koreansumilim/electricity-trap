# 누진레이더 (electricity-trap) — 2027 전기요금 누진제 ‘함정’ 계산기

- **라이브**: https://koreansumilim.github.io/electricity-trap/
- **저장소**: `koreansumilim/electricity-trap` (GitHub Pages · main / root)
- **원본 초안**: 1팀(`@limsumi58`) 인계 `4-tool-3-electricity-trap-calc.html` (2026-12-26)
- **기준 확인일**: 2026-12-27 (한전 공식 요금표·연료비조정단가 교차 확인)

## 기능

- 주택용 저압/고압 · 월(계절: 7·8월 하계 누진 완화, 12~2월 슈퍼유저) · 월 사용량(kWh) · 연료비조정단가(기본 +5.0원/kWh) · TV 수신료(2,500원, 선택)
- 예상 청구액 = 기본요금 + 전력량요금(구간별 누적) + 기후환경요금 9.0원/kWh + 연료비조정요금 ± 연료비조정단가 + 부가가치세 10% + 전력산업기반기금 2.7% (기금·최종 청구액 10원 미만 절사)
- 다음 경계(200·400·450·1,000kWh)까지 남은 사용량과 경계에서 1kWh 더 쓸 때의 점프 금액 경고
- 가전별 추가요금(16종 프리셋 + 직접 입력)
- 사용량별 예상 청구액 표 · 결과 복사 · `localStorage` 자동 저장(`kj_power_radar_v1`)

## 요금 기준 (2026-12-27 교차 확인)

| 구분 | 1구간 (기타 200 / 하계 300kWh 이하) | 2구간 (기타 400 / 하계 450kWh 이하) | 3구간 (초과) |
|---|---|---|---|
| 주택용 저압 기본요금 | 910원 | 1,600원 | 7,300원 |
| 주택용 저압 전력량요금 | 120.0원/kWh | 214.6원/kWh | 307.3원/kWh |
| 주택용 고압 기본요금 | 730원 | 1,260원 | 6,060원 |
| 주택용 고압 전력량요금 | 105.0원/kWh | 174.0원/kWh | 242.3원/kWh |
| 슈퍼유저 (7~8월·12~2월 1,000kWh 초과분) | 저압 736.2원/kWh · 고압 601.3원/kWh | | |

- **2027년 1분기 연료비조정단가 +5.0원/kWh** — 한전 2026-12-21 공지(4분기와 같은 +5원, 19분기 연속 상한). 필요조정단가는 12.9원이지만 상한 적용.
- 기후환경요금 9.0원/kWh · 전력산업기반기금 2.7%(2025-07-01~) · 부가가치세 10% · TV 수신료 2,500원(2025-11 고지분부터 전기요금과 결합 고지)
- 출처: 한국전력공사 주택용 전력 요금표(기본공급약관 별표 1, 저압·고압), 한전 2027년 1분기 연료비조정단가 산정내역 공지(2026-12-21)

> ⚠️ **초안 오기 수정(2026-12-27)**: 1팀 초안은 슈퍼유저 단가를 저압·고압 모두 736.2원으로 계산했으나, 한전 요금표상 **고압 슈퍼유저는 601.3원/kWh**입니다. 계약종류별 슈퍼유저 단가(`SUPER_RATE = {low: 736.2, high: 601.3}`)로 고치고 요금표·FAQ 문구도 함께 정리했습니다.

## 갱신 메모

- **연료비조정단가는 분기마다 바뀝니다.** 분기 첫날(1/1·4/1·7/1·10/1) 한전 공지 확인 후 `fuel-input` 기본값(`state.fuel = 5`)과 안내 문구, 푸터 출처의 분기 표기를 갱신하세요.
- 기본요금·전력량요금·기후환경요금·기금 요율이 바뀌면 `RATES`·`CLIMATE`·`FUND_RATE`·`SUPER_RATE` 상수를 교체합니다.

## 수익화 슬롯

- **AdSense**: placeholder 2곳 제거(승인 광고 단위 수령 후 `data-ad-slot` 자리에 삽입).
- **쿠팡 파트너스**: `data-aff-slot="coupang-1"` 섹션을 `hidden`으로 둠 — 1팀 `?subid=webtool` 단축 링크 발급 후 `hidden` 해제 + 상품 카드 추가. 대가성 문구(`이 페이지는 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.`) 유지.
- **AI 부수익 진단기 배너**: `#ai-kit-banner` → https://koreansumilim.github.io/ai-income-finder/ (`target="_blank" rel="noopener"`).
- **GoatCounter**: `koreansumilim` 비공개 통계 — `</body>` 직전 표준 태그 1회.
- **a2hs**: `a2hs.js`(공용 `projects/shared/a2hs.js`와 바이트 동일) + `manifest.webmanifest` + `icons/` + `<div class="a2hs-slot" data-a2hs data-a2hs-lang="ko"></div>`.

## 파일

- `index.html` — 단일 파일 앱(인라인 CSS/JS) + a2hs.js (동일 출처)
- `favicon.svg`, `icons/`(192·512·apple-touch), `manifest.webmanifest`, `a2hs.js`, `robots.txt`, `sitemap.xml`, `.nojekyll`
- `tests/verify_app.py` — 로컬 Playwright + 파이썬 레퍼런스 검증(`python3 tests/verify_app.py`)

## 검증

```bash
cd /workspace/projects/electricity-trap && python3 tests/verify_app.py
```
