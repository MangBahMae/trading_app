# 고정 표본 비교군 차이 통합 검증 (연구 사본 전용)

이 브랜치는 PR #19의 c0cd5c3afcb897ab5c7b007a996b3d5cb577fae6 스냅샷에 PR #18의 683882fa04a0b7498a4a359488e76b79cf33170f에서 matched_gap.py, 테스트, CLI 세 파일만 추가한 별도 연구 사본이다. 기존 브랜치에 병합하거나 배포하기 위한 것이 아니다. #19의 docs/AUTONOMOUS_HANDOFF.md는 보존했다. 기존 CI의 main 대상 Draft PR 검사만 사용하며 배포 workflow_dispatch는 실행하지 않는다. 테스트는 고정 CSV를 읽고 비교 모집단 및 가중치가 기존 보고서와 일치하는지 확인한 뒤 CI 로그에 CCX_MATCHED_GAP_RESULT를 출력한다. 15/30/60일, 2,000회, seed 20261205는 이전 작업 설정 그대로다. 결과는 탐색적이며 독립 검증이 아니다. 개인 DB, 원래 신호 코드, 운영 서버 변경 없음.
