import 'dart:convert';

import 'package:flutter/material.dart';
import '../../services/api_service.dart';

class EpraWorkingTab extends StatefulWidget {
  final dynamic initialCaseId;

  const EpraWorkingTab({super.key, this.initialCaseId});

  @override
  State<EpraWorkingTab> createState() => _EpraWorkingTabState();
}

class _EpraWorkingTabState extends State<EpraWorkingTab> {
  final ApiService _apiService = ApiService();

  static const Color navy = Color(0xFF071B33);
  static const Color royalBlue = Color(0xFF0875F5);
  static const Color mutedText = Color(0xFF64748B);
  static const Color borderColor = Color(0xFFE2E8F0);

  bool _loadingCases = true;
  bool _loadingEpra = false;
  bool _runningEpra = false;
  String? _errorMessage;

  List<Map<String, dynamic>> _cases = [];
  dynamic _selectedCaseId;
  Map<String, dynamic>? _summary;
  List<Map<String, dynamic>> _rankedEvidence = [];
  Map<String, dynamic>? _selectedDetail;

  @override
  void initState() {
    super.initState();
    _selectedCaseId = widget.initialCaseId;
    _loadCases();
  }

  Future<void> _loadCases() async {
    setState(() {
      _loadingCases = true;
      _errorMessage = null;
    });

    try {
      if (_selectedCaseId != null) {
        setState(() => _loadingCases = false);
        await _loadStoredEpra();
        return;
      }

      final res = await _apiService.getCyberExpertDashboardCases();
      if (res.statusCode == 200) {
        final decoded = jsonDecode(res.body);
        final list = decoded is List
            ? decoded.whereType<Map>().map((e) => Map<String, dynamic>.from(e)).toList()
            : <Map<String, dynamic>>[];
        if (!mounted) return;
        setState(() {
          _cases = list;
          _selectedCaseId = list.isNotEmpty ? (list.first["case_id"] ?? list.first["id"]) : null;
          _loadingCases = false;
        });
        if (_selectedCaseId != null) {
          await _loadStoredEpra();
        }
      } else {
        if (!mounted) return;
        setState(() {
          _errorMessage = "Failed to load assigned cases (${res.statusCode})";
          _loadingCases = false;
        });
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = "Error loading cases: $e";
        _loadingCases = false;
      });
    }
  }

  Future<void> _loadStoredEpra() async {
    if (_selectedCaseId == null) return;
    setState(() {
      _loadingEpra = true;
      _errorMessage = null;
      _selectedDetail = null;
    });

    try {
      final responses = await Future.wait([
        _apiService.getCaseEpraSummary(_selectedCaseId),
        _apiService.getCaseEpraEvidence(_selectedCaseId),
      ]);

      final sumRes = responses[0];
      final listRes = responses[1];

      if (!mounted) return;
      setState(() {
        if (sumRes.statusCode == 200) {
          final decodedSum = jsonDecode(sumRes.body);
          _summary = decodedSum is Map<String, dynamic> ? decodedSum : null;
        }
        if (listRes.statusCode == 200) {
          final decodedList = jsonDecode(listRes.body);
          _rankedEvidence = decodedList is List
              ? decodedList.whereType<Map>().map((e) => Map<String, dynamic>.from(e)).toList()
              : [];
        }
        _loadingEpra = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = "Failed to load EPRA results: $e";
        _loadingEpra = false;
      });
    }
  }

  Future<void> _runEpraAnalysis() async {
    if (_selectedCaseId == null) return;
    setState(() {
      _runningEpra = true;
      _errorMessage = null;
      _selectedDetail = null;
    });

    try {
      final res = await _apiService.runCaseEpraProcess(_selectedCaseId);
      if (res.statusCode == 200) {
        final data = jsonDecode(res.body);
        if (!mounted) return;
        setState(() {
          _summary = data["summary"] is Map<String, dynamic> ? data["summary"] : null;
          _rankedEvidence = (data["ranked_evidence"] as List?)
                  ?.whereType<Map>()
                  .map((e) => Map<String, dynamic>.from(e))
                  .toList() ??
              [];
          _runningEpra = false;
        });
      } else {
        String detail = "EPRA execution failed (${res.statusCode})";
        try {
          final err = jsonDecode(res.body);
          if (err is Map && err["detail"] != null) detail = err["detail"].toString();
        } catch (_) {}
        if (!mounted) return;
        setState(() {
          _errorMessage = detail;
          _runningEpra = false;
        });
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = "EPRA execution error: $e";
        _runningEpra = false;
      });
    }
  }

  Future<void> _loadEvidenceDetail(String evidenceId) async {
    if (_selectedCaseId == null) return;
    try {
      final res = await _apiService.getCaseEpraEvidenceDetail(_selectedCaseId, evidenceId);
      if (res.statusCode == 200 && mounted) {
        final decoded = jsonDecode(res.body);
        setState(() {
          _selectedDetail = decoded is Map<String, dynamic> ? decoded : null;
        });
      }
    } catch (_) {}
  }

  Color _priorityColor(String? priority) {
    switch ((priority ?? "").toUpperCase()) {
      case "CRITICAL":
        return const Color(0xFFDC2626);
      case "HIGH":
        return const Color(0xFFF97316);
      case "MEDIUM":
        return royalBlue;
      case "LOW":
        return const Color(0xFF10B981);
      default:
        return mutedText;
    }
  }

  String _fmtFactor(dynamic val, {String fallback = "Pending"}) {
    if (val == null) return fallback;
    final d = double.tryParse(val.toString());
    if (d == null) return val.toString();
    return d.toStringAsFixed(4);
  }

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      padding: const EdgeInsets.all(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _buildHeader(),
          const SizedBox(height: 16),
          if (_errorMessage != null)
            Container(
              width: double.infinity,
              margin: const EdgeInsets.only(bottom: 12),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0xFFFEF2F2),
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: const Color(0xFFFECACA)),
              ),
              child: Text(_errorMessage!, style: const TextStyle(color: Color(0xFFB91C1C), fontWeight: FontWeight.w600)),
            ),
          if (_loadingCases || _loadingEpra || _runningEpra)
            const Center(child: Padding(padding: EdgeInsets.all(32), child: CircularProgressIndicator()))
          else ...[
            if (_summary != null) _buildSummaryCards(),
            const SizedBox(height: 16),
            _buildRankedEvidenceList(),
            if (_selectedDetail != null) ...[
              const SizedBox(height: 16),
              _buildSelectedDetailCard(),
            ],
          ],
        ],
      ),
    );
  }

  Widget _buildHeader() {
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: borderColor),
      ),
      child: Row(
        children: [
          Container(
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: royalBlue.withOpacity(0.1),
              borderRadius: BorderRadius.circular(10),
            ),
            child: const Icon(Icons.auto_awesome_rounded, color: royalBlue, size: 26),
          ),
          const SizedBox(width: 14),
          const Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text("EPRA Scoring & Prioritization", style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800, color: navy)),
                SizedBox(height: 3),
                Text(
                  "Integrates CBIR Semantic Intelligence (SI) with AR, CI, BI, and II to compute IPI & EPRA Score.",
                  style: TextStyle(fontSize: 12.5, color: mutedText),
                ),
              ],
            ),
          ),
          if (_cases.isNotEmpty && widget.initialCaseId == null)
            SizedBox(
              width: 200,
              child: DropdownButtonFormField<dynamic>(
                value: _selectedCaseId,
                decoration: const InputDecoration(labelText: "Select Case", border: OutlineInputBorder(), isDense: true),
                items: _cases.map((c) {
                  final id = c["case_id"] ?? c["id"];
                  return DropdownMenuItem(value: id, child: Text(id.toString()));
                }).toList(),
                onChanged: (val) {
                  setState(() => _selectedCaseId = val);
                  _loadStoredEpra();
                },
              ),
            ),
          const SizedBox(width: 12),
          ElevatedButton.icon(
            onPressed: (_selectedCaseId == null || _runningEpra) ? null : _runEpraAnalysis,
            icon: const Icon(Icons.play_arrow_rounded),
            label: const Text("Run EPRA Analysis"),
            style: ElevatedButton.styleFrom(backgroundColor: royalBlue, foregroundColor: Colors.white),
          ),
        ],
      ),
    );
  }

  Widget _buildSummaryCards() {
    final s = _summary!;
    final metrics = [
      ("Total Evidence", "${s["total_evidence"] ?? 0}", navy),
      ("Critical", "${s["critical"] ?? 0}", const Color(0xFFDC2626)),
      ("High", "${s["high"] ?? 0}", const Color(0xFFF97316)),
      ("Medium", "${s["medium"] ?? 0}", royalBlue),
      ("Average EPRA", "${s["average_epra_score"] ?? 0.0}", const Color(0xFF10B981)),
    ];
    return Wrap(
      spacing: 12,
      runSpacing: 12,
      children: metrics.map((m) {
        return Container(
          width: 165,
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(10),
            border: Border.all(color: borderColor),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(m.$1, style: const TextStyle(fontSize: 11.5, color: mutedText, fontWeight: FontWeight.w600)),
              const SizedBox(height: 6),
              Text(m.$2, style: TextStyle(fontSize: 20, fontWeight: FontWeight.w900, color: m.$3)),
            ],
          ),
        );
      }).toList(),
    );
  }

  Widget _buildRankedEvidenceList() {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: borderColor),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text("Prioritized Evidence & SI (Semantic Intelligence) Scores", style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800, color: navy)),
          const SizedBox(height: 12),
          if (_rankedEvidence.isEmpty)
            const Padding(
              padding: EdgeInsets.all(16),
              child: Text("No EPRA scores calculated yet for this case. Click 'Run EPRA Analysis'.", style: TextStyle(color: mutedText)),
            )
          else
            ..._rankedEvidence.map((item) {
              final evId = item["evidence_id"]?.toString() ?? "";
              final si = item["semantic_intelligence"];
              final semStatus = item["semantic_status"]?.toString() ?? "PENDING";
              final priority = item["priority"]?.toString() ?? "PENDING";
              final pColor = _priorityColor(priority);

              return InkWell(
                onTap: () => _loadEvidenceDetail(evId),
                child: Container(
                  margin: const EdgeInsets.only(bottom: 10),
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: const Color(0xFFF8FAFC),
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(color: borderColor),
                  ),
                  child: Row(
                    children: [
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                        decoration: BoxDecoration(color: navy, borderRadius: BorderRadius.circular(6)),
                        child: Text("#${item["rank"] ?? "-"}", style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 12)),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text("$evId • ${item["file_name"] ?? ""}", style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13, color: navy)),
                            const SizedBox(height: 3),
                            Text(
                              "Type: ${item["evidence_type"] ?? "-"}  |  Category: ${item["category"] ?? "-"}",
                              style: const TextStyle(fontSize: 11.5, color: mutedText),
                            ),
                            const SizedBox(height: 4),
                            Wrap(
                              spacing: 10,
                              children: [
                                Text("AR: ${_fmtFactor(item["authenticity_risk"])}", style: const TextStyle(fontSize: 11, color: navy)),
                                Text("CI: ${_fmtFactor(item["context_intelligence"])}", style: const TextStyle(fontSize: 11, color: navy)),
                                Text("BI: ${_fmtFactor(item["behaviour_intelligence"])}", style: const TextStyle(fontSize: 11, color: navy)),
                                Text(
                                  "SI: ${si != null ? _fmtFactor(si) : ((item["evidence_type"]?.toString().toUpperCase() == "IMAGE") ? 'Pending CBIR' : 'Unavailable')} ($semStatus${item["semantic_method"] != null ? ' • ${item["semantic_method"]}' : ''})",
                                  style: TextStyle(fontSize: 11, fontWeight: FontWeight.w800, color: si != null ? royalBlue : const Color(0xFFF59E0B)),
                                ),
                                Text("II: ${_fmtFactor(item["investigative_intelligence"])}", style: const TextStyle(fontSize: 11, color: navy)),
                              ],
                            ),
                          ],
                        ),
                      ),
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.end,
                        children: [
                          Text("EPRA: ${item["epra_score"] ?? "-"}", style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w900, color: navy)),
                          const SizedBox(height: 4),
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                            decoration: BoxDecoration(color: pColor.withOpacity(0.12), borderRadius: BorderRadius.circular(6)),
                            child: Text(priority, style: TextStyle(fontSize: 11, fontWeight: FontWeight.w800, color: pColor)),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              );
            }),
        ],
      ),
    );
  }

  Widget _buildSelectedDetailCard() {
    final d = _selectedDetail!;
    final cbirMatches = (d["cbir_matches"] as List?)
            ?.whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList() ??
        [];

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: royalBlue.withOpacity(0.4)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text("Evidence EPRA + CBIR Detail: ${d["evidence_id"]} (${d["file_name"]})", style: const TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800, color: navy)),
          const SizedBox(height: 6),
          Text(
            "IPI: ${_fmtFactor(d["ipi"])}  |  EPRA Score: ${d["epra_score"]}  |  SI: ${d["semantic_intelligence"] != null ? _fmtFactor(d["semantic_intelligence"]) : ((d["evidence_type"]?.toString().toUpperCase() == "IMAGE") ? 'Pending CBIR' : 'Unavailable')} (${d["semantic_status"]}${d["semantic_method"] != null ? ' • ${d["semantic_method"]}' : ''})",
            style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: royalBlue),
          ),
          if (cbirMatches.isNotEmpty) ...[
            const SizedBox(height: 10),
            const Text("Linked CBIR Top Matches:", style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: navy)),
            const SizedBox(height: 6),
            ...cbirMatches.map((m) => Text(
                  "#${m["rank"]} ${m["evidence_id"]} [${m["category"]}] — ${m["similarity_percentage"]}% (Semantic: ${m["semantic_score"]}) • ${m["classification"]}",
                  style: const TextStyle(fontSize: 12, color: navy),
                )),
          ],
        ],
      ),
    );
  }
}
