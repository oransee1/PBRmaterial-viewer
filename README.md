# [PBR] Material Viewer & Blender Pipeline

![[PBR] 재질 뷰어 실행 화면](docs/preview.jpg)

![[PBR] 모델 뷰어 실행 화면](docs/model-preview.png)

블렌더가 설치되어 있지 않은 PC 환경에서도 로컬 폴더의 PBR 재질(Megascans/Fab 스타일)을 **실시간 3D PBR 뷰어**와 **썸네일 갤러리**로 즉시 확인하고, 필요 시 **BlenderMCP(`127.0.0.1:9877`)** 또는 **헤드리스 Blender(`preview_material.py`)**로 바로 임포트할 수 있는 독립형 애플리케이션입니다.

## 아키텍처 로드뷰 (Understand-Anything)

![Understand-Anything 아키텍처 로드뷰](docs/understand-roadview.png)

## 실행 방법

```powershell
python run_viewer.py
```

실행 시 `http://127.0.0.1:8765` 로컬 서버가 시작되며 기본 브라우저에서 `[PBR] 재질 뷰어`가 자동으로 열립니다.

## 주요 기능

1. **Fab / Megascans 스타일 재질 갤러리 & 썸네일 캐시**
   - `폴더 선택` 버튼(OS 폴더 선택 다이얼로그) 또는 경로 입력으로 로컬 PC의 재질 폴더 일괄 스캔
   - `샘플 재질` 버튼으로 내장 PBR 세트(`forest_mediterranean_roc`, `MAT_Floor_Oak_Planks`, `Old_Brick_Wall_2K`, `xdjrbag_2K_Partial`) 즉시 체험
   - 3D 썸네일 자동 렌더링 및 `cache/{folder_hash}.png` 로컬 캐싱
2. **블렌더 뷰포트 스타일 실시간 3D PBR 프리뷰 (Three.js)**
   - **4종 프리뷰 메쉬**: `Shader Ball` (화이트 크래들), `Sphere`, `Plane (Tile)`, `Corner (Wall)`
   - **PBR 맵 자동 분류 및 색공간 규칙**:
     - `BaseColor` (`sRGB`) + `AO` (`Non-Color`, 기본 Factor `0.30` Multiply)
     - `Roughness` (`Non-Color`, 없을 경우 `Gloss` 반전)
     - `Normal` (`Non-Color`, DirectX Y 반전 토글)
     - `Bump/Height` (Normal 없을 시 주 범프, 있을 시 보조 옵션)
     - `Cavity` / `Specular` 옵션 토글
3. **Blender 연동 모듈**
   - `임포트 [PBR] 재질 블렌더 추가`: 실행 중인 BlenderMCP(`127.0.0.1:9877`)에 `execute_blender_code` 전송
   - `bpy 노드 스크립트 보기 / 복사`: 블렌더 Scripting 탭에 바로 붙여넣기 가능한 코드 생성
   - `Translucent_Glass_Blue` 보호 및 폴더명 접두사(`{prefix}_PBR_Mat`) 자동 적용

## 업데이트 내역

### 2026-12-31
- **PyQt6 데스크톱 앱 전환 및 안정화**
  - `run_viewer.py` 실행 시 기본 브라우저 대신 PyQt6 네이티브 `MainWindow`(`Material` / `Model` 탭)로 실행
  - `ModelTabWidget` 상단 초기화(`종료`) 버튼 추가 및 `QWebEngineView` 다크 배경, `AA_ShareOpenGLContexts`, 렌더러 자동 복구 적용
- **3D 모델 뷰어 및 Blender 오브젝트 임포트 연동**
  - `.glb`, `.gltf`, `.fbx`, `.obj`, `.blend` 로컬 3D 모델 실시간 프리뷰 및 BlenderMCP 오브젝트 추가(`offset_xyz` 포함) 지원
  - `BLENDER_PATH` 자동 감지·수동 선택 및 `.blend` / `.fbx`(`assimp-py`·`trimesh`) → `.glb` 비동기 캐시 변환 추가
  - 대용량 FBX(>150MB) 메모리 가드, 동적 near/far 클리핑(Z-fighting 완화), 솔리드 기본 렌더링 및 비파괴 와이어프레임 오버레이 적용
  - 중클릭(휠 버튼) 드래그 오브젝트 이동, 휠 모드 전환, 원점 리셋 기능 추가
- **로딩 UI 및 파이프라인 개선**
  - 모델 로딩 진행률 팝업(`ModelLoadProgressDialog`: 실시간 `QProgressBar`, 경과 시간, `request_id` 취소 가드) 추가
  - HTTP `no-store` 캐시 헤더 적용 및 lookdev/bake/glb 파이프라인 추가

## 테스트 실행

```powershell
python -m unittest discover -s tests -v
```
