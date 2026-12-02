class ApiConstants {
  static const String baseUrl =
      "https://digitalevidence-epra.onrender.com";

  // Auth
  static const String login = "$baseUrl/login/";
  static const String register = "$baseUrl/register/";

  // Roles / Locations
  static const String roles = "$baseUrl/roles/";
  static const String locations = "$baseUrl/locations/";

  static String cyberCells(int cityId) =>
      "$baseUrl/cyber-cells/$cityId/";

  // Approval Requests
  static const String pendingRegistrations =
      "$baseUrl/admin/pending-registrations";

  static String approveRegistration(int registrationId) =>
      "$baseUrl/admin/approve/$registrationId";

  static String rejectRegistration(int registrationId) =>
      "$baseUrl/admin/reject/$registrationId";

  // User Management
  static const String users = "$baseUrl/users/";

  static String userById(int userId) =>
      "$baseUrl/users/$userId";

  static String searchUsers(String keyword) =>
      "$baseUrl/users/search?keyword=${Uri.encodeQueryComponent(keyword)}";

  static String updateUser(int userId) =>
      "$baseUrl/users/$userId";

  static String updateUserStatus(int userId) =>
      "$baseUrl/users/$userId/status";

  static const String branchUsers =
      "$baseUrl/users/branch-users";

  // ============================================================
  // CASE ACTIVITY
  // ============================================================

  static const String caseBoard =
      "$baseUrl/cases/board";

  static String caseDetails(int caseId) =>
      "$baseUrl/cases/$caseId";

  static String caseTimeline(int caseId) =>
      "$baseUrl/cases/$caseId/timeline";

  static String assignInvestigator(int caseId) =>
      "$baseUrl/cases/$caseId/assign";

  // Profile
  static const String profile = "$baseUrl/profile/";

  // Settings
  static const String settings = "$baseUrl/settings/";

  // Change Password
  static const String changePassword =
      "$baseUrl/change-password/";

  // ============================================================
  // NEW CASE
  // ============================================================

  static const String createCase =
      "$baseUrl/cases/";

  // ============================================================
  // NOTIFICATIONS
  // ============================================================

  static const String notifications =
      "$baseUrl/notifications/";

  static const String unreadNotificationCount =
      "$baseUrl/notifications/unread-count";

  static String markNotificationRead(
    int notificationId,
  ) =>
      "$baseUrl/notifications/$notificationId/read";

  static const String investigators =
      "$baseUrl/users/investigators";

  static const String cyberExperts =
      "$baseUrl/users/cyber-experts";

  static String assignCyberExpert(int caseId) =>
      "$baseUrl/cases/$caseId/assign-cyber-expert";

  // ============================================================
  // DASHBOARD
  // ============================================================

  static const String dashboardStats =
      "$baseUrl/dashboard/stats";

  static const String dashboardRecentCases =
      "$baseUrl/dashboard/recent-cases";

  static const String dashboardPriority =
      "$baseUrl/dashboard/priority";

  // ============================================================
  // CYBER EXPERT DASHBOARD
  // ============================================================

  static String get cyberExpertDashboardStats =>
      "$baseUrl/cyber-expert/dashboard/stats";

  static String get cyberExpertDashboardCases =>
      "$baseUrl/cyber-expert/dashboard/cases";

  static String get cyberExpertDashboardCaseStatus =>
      "$baseUrl/cyber-expert/dashboard/case-status";

  static const String cyberExpertMyCases =
      "$baseUrl/cyber-expert/my-cases";

  // ============================================================
  // HASH VERIFICATION & EVIDENCE (CASE-WISE)
  // ============================================================

  static String caseHashSummary(dynamic caseId) =>
      "$baseUrl/cases/$caseId/hash-verification/summary";

  static String caseEvidence(dynamic caseId) =>
      "$baseUrl/cases/$caseId/evidence";

  static String evidenceHashVerification(dynamic caseId, dynamic evidenceId) =>
      "$baseUrl/cases/$caseId/evidence/$evidenceId/hash-verification";

  static String uploadCaseEvidence(dynamic caseId) =>
      "$baseUrl/cases/$caseId/evidence";

  static String evidenceImagePreview(dynamic caseId, dynamic evidenceId) =>
      "$baseUrl/cases/$caseId/evidence/$evidenceId/preview";

  // ============================================================
  // CBIR (CONTENT-BASED IMAGE RETRIEVAL)
  // ============================================================

  static String caseCbirEligibleImages(dynamic caseId) =>
      "$baseUrl/cases/$caseId/cbir/eligible-images";

  static String caseCbirCompare(dynamic caseId) =>
      "$baseUrl/cases/$caseId/cbir/compare";

  static String caseCbirSearchUpload(dynamic caseId) =>
      "$baseUrl/cases/$caseId/cbir/search-upload";

  static String caseCbirSearchText(dynamic caseId) =>
      "$baseUrl/cases/$caseId/cbir/search-text";

  static String caseCbirCapabilities(dynamic caseId) =>
      "$baseUrl/cases/$caseId/cbir/capabilities";

  // ============================================================
  // UNIFIED MULTI-MODAL RETRIEVAL
  // ============================================================

  static String caseRetrievalEligible(dynamic caseId) =>
      "$baseUrl/cases/$caseId/retrieval/eligible";

  static String caseRetrievalSearch(dynamic caseId) =>
      "$baseUrl/cases/$caseId/retrieval/search";

  static String caseRetrievalSearchUpload(dynamic caseId) =>
      "$baseUrl/cases/$caseId/retrieval/search-upload";

  // ============================================================
  // EPRA (EVIDENCE PRIORITIZATION & RISK ANALYSIS)
  // ============================================================

  static String caseEpraProcess(dynamic caseId) =>
      "$baseUrl/cases/$caseId/epra/process";

  static String caseEpraSummary(dynamic caseId) =>
      "$baseUrl/cases/$caseId/epra/summary";

  static String caseEpraEvidence(dynamic caseId) =>
      "$baseUrl/cases/$caseId/epra/evidence";

  static String caseEpraEvidenceDetail(dynamic caseId, dynamic evidenceId) =>
      "$baseUrl/cases/$caseId/epra/evidence/$evidenceId";

  // ============================================================
  // SUSPECT / ENTITY RANKING (POSSIBLE ENTITIES)
  // ============================================================

  static String casePossibleEntitiesProcess(dynamic caseId) =>
      "$baseUrl/cases/$caseId/possible-entities/process";

  static String casePossibleEntities(dynamic caseId) =>
      "$baseUrl/cases/$caseId/possible-entities";

  static String casePossibleEntitiesSummary(dynamic caseId) =>
      "$baseUrl/cases/$caseId/possible-entities/summary";

  static String casePossibleEntityDetail(dynamic caseId, dynamic entityId) =>
      "$baseUrl/cases/$caseId/possible-entities/$entityId";

  // ============================================================
  // RELATIONSHIP GRAPH
  // ============================================================

  static String caseGraph(dynamic caseId) =>
      "$baseUrl/cases/$caseId/graph";

  static String caseGraphNode(dynamic caseId, String nodeId) =>
      "$baseUrl/cases/$caseId/graph/node/${Uri.encodeComponent(nodeId)}";

  static String caseGraphPath(
    dynamic caseId,
    String sourceId,
    String targetId,
  ) =>
      "$baseUrl/cases/$caseId/graph/path?source_id=${Uri.encodeQueryComponent(sourceId)}&target_id=${Uri.encodeQueryComponent(targetId)}";

  // ============================================================
  // REPORTS
  // ============================================================

  static String reportDownload(dynamic caseId) =>
      "$baseUrl/reports/$caseId/download";
}
