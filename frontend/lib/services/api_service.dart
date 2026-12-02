import 'dart:convert';

import 'package:http/http.dart' as http;

import '../utils/api_constants.dart';
import 'package:shared_preferences/shared_preferences.dart';
class ApiService {
  // =========================================================
  // ROLES
  // =========================================================

  Future<http.Response> getRoles() async {
    return await http.get(
      Uri.parse(ApiConstants.roles),
      headers: {
        "Content-Type": "application/json",
      },
    );
  }

  // =========================================================
  // CITIES / LOCATIONS
  // =========================================================

  Future<http.Response> getLocations() async {
    return await http.get(
      Uri.parse(ApiConstants.locations),
      headers: {
        "Content-Type": "application/json",
      },
    );
  }

  // =========================================================
  // CYBER CELLS
  // =========================================================

  Future<http.Response> getCyberCells(int cityId) async {
    return await http.get(
      Uri.parse(ApiConstants.cyberCells(cityId)),
      headers: {
        "Content-Type": "application/json",
      },
    );
  }

  // =========================================================
  // REGISTER
  // =========================================================

  Future<http.Response> registerUser(
    Map<String, dynamic> body,
  ) async {
    return await http.post(
      Uri.parse(ApiConstants.register),
      headers: {
        "Content-Type": "application/json",
      },
      body: jsonEncode(body),
    );
  }

  // =========================================================
  // APPROVAL REQUESTS
  // =========================================================

  // GET Pending Registration Requests
  Future<http.Response> getPendingRegistrations() async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.pendingRegistrations),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}
  // PUT Approve Registration
  Future<http.Response> approveRegistration(
  int registrationId,
) async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.put(
    Uri.parse(
      ApiConstants.approveRegistration(registrationId),
    ),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}

  // PUT Reject Registration
  Future<http.Response> rejectRegistration(
  int registrationId,
) async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.put(
    Uri.parse(
      ApiConstants.rejectRegistration(registrationId),
    ),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}
  // =========================================================
  // USER MANAGEMENT
  // =========================================================

  // GET All Users
  Future<http.Response> getUsers() async {
  final prefs = await SharedPreferences.getInstance();

  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.users),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}

 // GET Branch Users
Future<http.Response> getBranchUsers() async {
  final prefs = await SharedPreferences.getInstance();

  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.branchUsers),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}
  // GET Single User
  Future<http.Response> getUser(int userId) async {
    return await http.get(
      Uri.parse(ApiConstants.userById(userId)),
      headers: {
        "Content-Type": "application/json",
      },
    );
  }

  // GET Search Users
  Future<http.Response> searchUsers(String keyword) async {
    return await http.get(
      Uri.parse(ApiConstants.searchUsers(keyword)),
      headers: {
        "Content-Type": "application/json",
      },
    );
  }

  // PUT Update User
  Future<http.Response> updateUser(
    int userId,
    Map<String, dynamic> body,
  ) async {
    return await http.put(
      Uri.parse(ApiConstants.updateUser(userId)),
      headers: {
        "Content-Type": "application/json",
      },
      body: jsonEncode(body),
    );
  }

  // PUT Activate / Deactivate User
  Future<http.Response> updateUserStatus(
    int userId,
    bool isActive,
  ) async {
    return await http.put(
      Uri.parse(ApiConstants.updateUserStatus(userId)),
      headers: {
        "Content-Type": "application/json",
      },
      body: jsonEncode({
        "is_active": isActive,
      }),
    );
  }
  // =========================================================
// CASE ACTIVITY
// =========================================================

// GET Case Board
Future<http.Response> getCaseBoard() async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.caseBoard),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}
// GET Case Details
Future<http.Response> getCaseDetails(int caseId) async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.caseDetails(caseId)),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}

// GET Case Timeline
Future<http.Response> getCaseTimeline(int caseId) async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.caseTimeline(caseId)),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}

// PUT Assign Investigator
Future<http.Response> assignInvestigator(
  int caseId,
  int investigatorId,
) async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.put(
    Uri.parse(
      ApiConstants.assignInvestigator(caseId),
    ),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
    body: jsonEncode({
      "investigator_id": investigatorId,
    }),
  );
}
Future<http.Response> assignCyberExpert(
  int caseId,
  int cyberExpertId,
) async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.put(
    Uri.parse(
      ApiConstants.assignCyberExpert(caseId),
    ),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
    body: jsonEncode({
      "cyber_expert_id": cyberExpertId,
    }),
  );
}
// =========================================================
// PROFILE
// =========================================================

// GET Profile
Future<http.Response> getProfile() async {
  final prefs = await SharedPreferences.getInstance();

  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.profile),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}

// PUT Update Profile
Future<http.Response> updateProfile(
  Map<String, dynamic> body,
) async {
  final prefs = await SharedPreferences.getInstance();

  final accessToken = prefs.getString("access_token");

  return await http.put(
    Uri.parse(ApiConstants.profile),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
    body: jsonEncode(body),
  );
}


// =========================================================
// SETTINGS
// =========================================================

// GET Settings
Future<http.Response> getSettings() async {
  return await http.get(
    Uri.parse(ApiConstants.settings),
    headers: {
      "Content-Type": "application/json",
    },
  );
}

// PUT Settings
Future<http.Response> updateSettings(
  Map<String, dynamic> body,
) async {
  return await http.put(
    Uri.parse(ApiConstants.settings),
    headers: {
      "Content-Type": "application/json",
    },
    body: jsonEncode(body),
  );
}


// =========================================================
// CHANGE PASSWORD
// =========================================================

Future<http.Response> changePassword(
  Map<String, dynamic> body,
) async {
  final prefs = await SharedPreferences.getInstance();

  final accessToken = prefs.getString("access_token");

  return await http.put(
    Uri.parse(ApiConstants.changePassword),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
    body: jsonEncode(body),
  );
}

// ============================================================
// NEW CASE
// ============================================================

// POST Create New Case
Future<http.Response> createCase(
  Map<String, dynamic> body,
) async {
  final prefs = await SharedPreferences.getInstance();

  final accessToken = prefs.getString("access_token");

  return await http.post(
    Uri.parse(ApiConstants.createCase),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
    body: jsonEncode(body),
  );
}
// ============================================================
// DASHBOARD
// ============================================================

// GET Dashboard Stats
Future<http.Response> getDashboardStats() async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.dashboardStats),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}

// GET Recent Cases
Future<http.Response> getDashboardRecentCases() async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.dashboardRecentCases),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}

// GET Priority Summary
Future<http.Response> getDashboardPriority() async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.dashboardPriority),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}
// ============================================================
// NOTIFICATIONS
// ============================================================

// GET All Notifications
Future<http.Response> getNotifications() async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");
  
  return await http.get(
    Uri.parse(ApiConstants.notifications),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}

// GET Unread Notification Count
Future<http.Response> getUnreadNotificationCount() async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(
      ApiConstants.unreadNotificationCount,
    ),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}

// PUT Mark Notification As Read
Future<http.Response> markNotificationRead(
  int notificationId,
) async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.put(
    Uri.parse(
      ApiConstants.markNotificationRead(
        notificationId,
      ),
    ),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}
Future<http.Response> getInvestigators() async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.investigators),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}
Future<http.Response> getCyberExperts() async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.cyberExperts),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}

// ============================================================
// CYBER EXPERT DASHBOARD
// ============================================================

// GET Cyber Expert Dashboard Stats
Future<http.Response> getCyberExpertDashboardStats() async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.cyberExpertDashboardStats),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}

// GET Cyber Expert Assigned / Recent Cases
Future<http.Response> getCyberExpertDashboardCases() async {
  final prefs = await SharedPreferences.getInstance();
  final accessToken = prefs.getString("access_token");

  return await http.get(
    Uri.parse(ApiConstants.cyberExpertDashboardCases),
    headers: {
      "Content-Type": "application/json",
      "Authorization": "Bearer $accessToken",
    },
  );
}

  // GET Cyber Expert Case Status
  Future<http.Response> getCyberExpertDashboardCaseStatus() async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.cyberExpertDashboardCaseStatus),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  // ============================================================
  // HASH VERIFICATION & EVIDENCE (CASE-WISE)
  // ============================================================

  // GET Case Hash Summary
  Future<http.Response> getCaseHashSummary(dynamic caseId) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.caseHashSummary(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  // GET Case Evidence List
  Future<http.Response> getCaseEvidence(dynamic caseId) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.caseEvidence(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  // GET Single Evidence Hash Details
  Future<http.Response> getEvidenceHashVerification(
    dynamic caseId,
    dynamic evidenceId,
  ) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.evidenceHashVerification(caseId, evidenceId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  // POST Upload Evidence to Case
  Future<http.StreamedResponse> uploadCaseEvidence(
    dynamic caseId,
    List<int> fileBytes,
    String fileName, {
    String? originalHash,
    String? category,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    final request = http.MultipartRequest(
      'POST',
      Uri.parse(ApiConstants.uploadCaseEvidence(caseId)),
    );

    request.headers["Authorization"] = "Bearer $accessToken";

    request.files.add(
      http.MultipartFile.fromBytes(
        'file',
        fileBytes,
        filename: fileName,
      ),
    );

    if (originalHash != null && originalHash.trim().isNotEmpty) {
      request.fields['original_hash'] = originalHash.trim();
    }

    if (category != null && category.trim().isNotEmpty) {
      request.fields['category'] = category.trim();
    }

    return await request.send();
  }

  // GET Evidence Image Preview Bytes
  Future<http.Response> getEvidenceImagePreview(
    dynamic caseId,
    dynamic evidenceId,
  ) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.evidenceImagePreview(caseId, evidenceId)),
      headers: {
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  // ============================================================
  // CBIR (CONTENT-BASED IMAGE RETRIEVAL)
  // ============================================================

  Future<http.Response> getCaseCbirEligibleImages(dynamic caseId) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.caseCbirEligibleImages(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  Future<http.Response> compareCaseCbirImage(
    dynamic caseId,
    String queryEvidenceId, {
    int topK = 5,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.post(
      Uri.parse(ApiConstants.caseCbirCompare(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
      body: jsonEncode({
        "query_evidence_id": queryEvidenceId,
        "top_k": topK,
      }),
    );
  }

  // ============================================================
  // UNIFIED MULTI-MODAL RETRIEVAL
  // ============================================================

  Future<http.Response> getCaseRetrievalEligible(dynamic caseId) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.caseRetrievalEligible(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  Future<http.Response> searchCaseMultimodal(
    dynamic caseId,
    String queryEvidenceId, {
    String? targetModality,
    int topK = 10,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    final payload = <String, dynamic>{
      "query_evidence_id": queryEvidenceId,
      "top_k": topK,
    };
    if (targetModality != null && targetModality != "ALL") {
      payload["target_modality"] = targetModality;
    }

    return await http.post(
      Uri.parse(ApiConstants.caseRetrievalSearch(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
      body: jsonEncode(payload),
    );
  }

  Future<http.StreamedResponse> searchCaseCbirByUpload(
    dynamic caseId,
    List<int> fileBytes,
    String fileName, {
    String? category,
    int topK = 5,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    final request = http.MultipartRequest(
      'POST',
      Uri.parse(ApiConstants.caseCbirSearchUpload(caseId)),
    );
    request.headers["Authorization"] = "Bearer $accessToken";
    request.files.add(
      http.MultipartFile.fromBytes(
        'file',
        fileBytes,
        filename: fileName,
      ),
    );
    request.fields['top_k'] = topK.toString();
    if (category != null && category.trim().isNotEmpty) {
      request.fields['category'] = category.trim();
    }
    return await request.send();
  }

  Future<http.Response> getCaseCbirCapabilities(dynamic caseId) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.caseCbirCapabilities(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  Future<http.Response> searchCaseCbirByText(
    dynamic caseId,
    String queryText, {
    String? category,
    int topK = 5,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    final payload = <String, dynamic>{
      "query_text": queryText,
      "top_k": topK,
    };
    if (category != null && category.trim().isNotEmpty && category != "All") {
      payload["category"] = category.trim();
    }

    return await http.post(
      Uri.parse(ApiConstants.caseCbirSearchText(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
      body: jsonEncode(payload),
    );
  }

  // ============================================================
  // EPRA (EVIDENCE PRIORITIZATION & RISK ANALYSIS)
  // ============================================================

  Future<http.Response> runCaseEpraProcess(dynamic caseId) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.post(
      Uri.parse(ApiConstants.caseEpraProcess(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
      body: jsonEncode({"demo_mode": false}),
    );
  }

  Future<http.Response> getCaseEpraSummary(dynamic caseId) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.caseEpraSummary(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  Future<http.Response> getCaseEpraEvidence(dynamic caseId) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.caseEpraEvidence(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  Future<http.Response> getCaseEpraEvidenceDetail(
    dynamic caseId,
    dynamic evidenceId,
  ) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.caseEpraEvidenceDetail(caseId, evidenceId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  // ============================================================
  // SUSPECT / ENTITY RANKING
  // ============================================================

  Future<http.Response> processCasePossibleEntities(dynamic caseId) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.post(
      Uri.parse(ApiConstants.casePossibleEntitiesProcess(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  Future<http.Response> getCasePossibleEntitiesSummary(dynamic caseId) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.casePossibleEntitiesSummary(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  Future<http.Response> getCasePossibleEntities(
    dynamic caseId, {
    String? entityType,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    final base = ApiConstants.casePossibleEntities(caseId);
    final url = (entityType != null && entityType != "ALL")
        ? "$base?entity_type=${Uri.encodeQueryComponent(entityType)}"
        : base;

    return await http.get(
      Uri.parse(url),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  Future<http.Response> getCasePossibleEntityDetail(
    dynamic caseId,
    dynamic entityId,
  ) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.casePossibleEntityDetail(caseId, entityId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  // ============================================================
  // RELATIONSHIP GRAPH
  // ============================================================

  Future<http.Response> getCaseGraph(dynamic caseId) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.caseGraph(caseId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  Future<http.Response> getCaseGraphPath(
    dynamic caseId,
    String sourceId,
    String targetId,
  ) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.caseGraphPath(caseId, sourceId, targetId)),
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer $accessToken",
      },
    );
  }

  // ============================================================
  // REPORTS
  // ============================================================

  Future<http.Response> downloadCaseReport(dynamic caseId) async {
    final prefs = await SharedPreferences.getInstance();
    final accessToken = prefs.getString("access_token");

    return await http.get(
      Uri.parse(ApiConstants.reportDownload(caseId)),
      headers: {
        "Authorization": "Bearer $accessToken",
      },
    );
  }
}

