// 화면 기능 플래그. 지우지 않고 꺼 둔 것을 여기서 되살린다.
// 테스트가 바꿔 볼 수 있게 featureFlags.showX처럼 속성으로 읽는다(백엔드 feature_flags.py와 같은 방식).
export const featureFlags = {
  // 차트 위의 "횡보 음영"과 2층 실험 버튼(통합 요약, 급락, 상승·급등, 돌파·재시험, 더블바텀, 더블탑, 트리플)
  showExperimentButtons: false,
};
