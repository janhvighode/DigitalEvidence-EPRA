import 'dart:convert';

import 'package:flutter/material.dart';
import '../../services/api_service.dart';

class SuspectRankingTab extends StatefulWidget {
  final dynamic initialCaseId;

  const SuspectRankingTab({super.key, this.initialCaseId});

  @override
  State<SuspectRankingTab> createState() => _SuspectRankingTabState();
}

class _SuspectRankingTabState extends State<SuspectRankingTab> {
  final ApiService _apiService = ApiService();

  static const Color navy = Color(0xFF071B33);
  static const Color royalBlue = Color(0xFF0875F5);
  static const Color mutedText = Color(0xFF64748B);
  static const Color borderColor = Color(0xFFE2E8F0);

  bool _loadingCases = true;
  bool _loadingData = false;
  bool _runningAnalysis = false;
  bool _findingPath = false;
  String? _errorMessage;
  String? _limitationsNote;

  List<Map<String, dynamic>> _cases = [];
  dynamic _selectedCaseId;

  Map<String, dynamic>? _summary;
  List<Map<String, dynamic>> _entities = [];
  Map<String, dynamic>? _selectedEntityDetail;
  String _selectedEntityTypeFilter = "ALL";

  Map<String, dynamic>? _graphData;
  String _selectedNodeTypeFilter = "ALL";
  String? _pathSourceId;
  String? _pathTargetId;
  Map<String, dynamic>? _pathResult;

  static const List<String> _entityFilters = [
    "ALL",
    "EMAIL",
    "IP ADDRESS",
    "CRYPTO WALLET",
    "ACCOUNT ID",
    "OTHER",
  ];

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
        await _loadAllCaseAnalytics();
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
          await _loadAllCaseAnalytics();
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

  Future<void> _loadAllCaseAnalytics() async {
    if (_selectedCaseId == null) return;
    setState(() {
      _loadingData = true;
      _errorMessage = null;
      _selectedEntityDetail = null;
      _pathResult = null;
    });

    try {
      final responses = await Future.wait([
        _apiService.getCasePossibleEntitiesSummary(_selectedCaseId),
        _apiService.getCasePossibleEntities(
          _selectedCaseId,
          entityType: _selectedEntityTypeFilter == "ALL" ? null : _selectedEntityTypeFilter,
        ),
        _apiService.getCaseGraph(_selectedCaseId),
      ]);

      final sumRes = responses[0];
      final listRes = responses[1];
      final graphRes = responses[2];

      if (!mounted) return;
      setState(() {
        if (sumRes.statusCode == 200) {
          final decoded = jsonDecode(sumRes.body);
          _summary = decoded is Map<String, dynamic> ? decoded : null;
        } else {
          _summary = null;
        }
        if (listRes.statusCode == 200) {
          final decoded = jsonDecode(listRes.body);
          _entities = decoded is List
              ? decoded.whereType<Map>().map((e) => Map<String, dynamic>.from(e)).toList()
              : [];
        } else {
          _entities = [];
        }
        if (graphRes.statusCode == 200) {
          final decoded = jsonDecode(graphRes.body);
          _graphData = decoded is Map<String, dynamic> ? decoded : null;
          final nodes = _graphNodes;
          _pathSourceId = nodes.isNotEmpty ? nodes.first["id"]?.toString() : null;
          _pathTargetId = nodes.length > 1 ? nodes[1]["id"]?.toString() : null;
        } else {
          _graphData = null;
        }
        _loadingData = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = "Error loading Suspect Ranking & Graph: $e";
        _loadingData = false;
      });
    }
  }

  Future<void> _runSuspectRanking() async {
    if (_selectedCaseId == null) return;
    setState(() {
      _runningAnalysis = true;
      _errorMessage = null;
      _limitationsNote = null;
      _selectedEntityDetail = null;
    });

    try {
      final res = await _apiService.processCasePossibleEntities(_selectedCaseId);
      if (res.statusCode == 200) {
        final data = jsonDecode(res.body);
        if (!mounted) return;
        setState(() {
          _summary = data["summary"] is Map<String, dynamic> ? data["summary"] : null;
          _entities = (data["ranked_entities"] as List?)
                  ?.whereType<Map>()
                  .map((e) => Map<String, dynamic>.from(e))
                  .toList() ??
              [];
          _limitationsNote = data["limitations_note"]?.toString();
          _runningAnalysis = false;
        });
        await _reloadGraphOnly();
      } else {
        if (!mounted) return;
        setState(() {
          _errorMessage = "Suspect Ranking execution failed (${res.statusCode}): ${res.body}";
          _runningAnalysis = false;
        });
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = "Suspect Ranking error: $e";
        _runningAnalysis = false;
      });
    }
  }

  Future<void> _reloadGraphOnly() async {
    if (_selectedCaseId == null) return;
    try {
      final res = await _apiService.getCaseGraph(_selectedCaseId);
      if (res.statusCode == 200 && mounted) {
        final decoded = jsonDecode(res.body);
        setState(() {
          _graphData = decoded is Map<String, dynamic> ? decoded : null;
          final nodes = _graphNodes;
          _pathSourceId ??= nodes.isNotEmpty ? nodes.first["id"]?.toString() : null;
          _pathTargetId ??= nodes.length > 1 ? nodes[1]["id"]?.toString() : null;
        });
      }
    } catch (_) {}
  }

  Future<void> _loadEntityDetail(String suspectId) async {
    if (_selectedCaseId == null) return;
    try {
      final res = await _apiService.getCasePossibleEntityDetail(_selectedCaseId, suspectId);
      if (res.statusCode == 200 && mounted) {
        setState(() {
          _selectedEntityDetail = jsonDecode(res.body) as Map<String, dynamic>?;
        });
      }
    } catch (_) {}
  }

  Future<void> _findGraphPath() async {
    if (_selectedCaseId == null || _pathSourceId == null || _pathTargetId == null) return;
    setState(() {
      _findingPath = true;
      _pathResult = null;
    });
    try {
      final res = await _apiService.getCaseGraphPath(_selectedCaseId, _pathSourceId!, _pathTargetId!);
      if (res.statusCode == 200 && mounted) {
        setState(() {
          _pathResult = jsonDecode(res.body) as Map<String, dynamic>?;
          _findingPath = false;
        });
      } else if (mounted) {
        setState(() => _findingPath = false);
      }
    } catch (_) {
      if (mounted) setState(() => _findingPath = false);
    }
  }

  List<Map<String, dynamic>> get _graphNodes =>
      (_graphData?["nodes"] as List?)
          ?.whereType<Map>()
          .map((e) => Map<String, dynamic>.from(e))
          .toList() ??
      [];

  List<Map<String, dynamic>> get _graphEdges =>
      (_graphData?["edges"] as List?)
          ?.whereType<Map>()
          .map((e) => Map<String, dynamic>.from(e))
          .toList() ??
      [];

  Color _entityColor(String entityType) {
    final t = entityType.toUpperCase();
    if (t.contains("EMAIL")) return royalBlue;
    if (t.contains("IP")) return const Color(0xFFEA580C);
    if (t.contains("CRYPTO")) return const Color(0xFF9333EA);
    if (t.contains("ACCOUNT")) return const Color(0xFF0D9488);
    return mutedText;
  }

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      padding: const EdgeInsets.all(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _buildHeaderCard(),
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
          if (_limitationsNote != null)
            Container(
              width: double.infinity,
              margin: const EdgeInsets.only(bottom: 12),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0xFFFFFBEB),
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: const Color(0xFFFDE68A)),
              ),
              child: Text(_limitationsNote!, style: const TextStyle(color: Color(0xFF92400E), fontSize: 12.5)),
            ),
          if (_loadingCases || _loadingData || _runningAnalysis)
            const Center(child: Padding(padding: EdgeInsets.all(28), child: CircularProgressIndicator()))
          else ...[
            if (_summary != null) ...[
              _buildSummaryCards(),
              const SizedBox(height: 16),
            ],
            _buildFilterChips(),
            const SizedBox(height: 12),
            _buildRankedEntitiesList(),
            if (_selectedEntityDetail != null) ...[
              const SizedBox(height: 16),
              _buildEntityDetailCard(),
            ],
            const SizedBox(height: 20),
            _buildRelationshipGraphSection(),
          ],
        ],
      ),
    );
  }

  Widget _buildHeaderCard() {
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
            child: const Icon(Icons.hub_rounded, color: royalBlue, size: 26),
          ),
          const SizedBox(width: 14),
          const Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  "Suspect / Entity Ranking & Relationship Graph",
                  style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800, color: navy),
                ),
                SizedBox(height: 3),
                Text(
                  "Extracts genuine identifiers from case evidence, ranks linked entities by total EPRA score, and visualizes forensic relationships.",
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
                  _loadAllCaseAnalytics();
                },
              ),
            ),
          const SizedBox(width: 12),
          ElevatedButton.icon(
            onPressed: (_selectedCaseId == null || _runningAnalysis) ? null : _runSuspectRanking,
            icon: const Icon(Icons.play_arrow_rounded),
            label: const Text("Run Suspect Ranking"),
            style: ElevatedButton.styleFrom(backgroundColor: royalBlue, foregroundColor: Colors.white),
          ),
        ],
      ),
    );
  }

  Widget _buildSummaryCards() {
    final s = _summary!;
    final cards = [
      ("Possible Entities", "${s["total_suspects_entities"] ?? 0}", navy),
      ("Email IDs", "${s["email_addresses"] ?? 0}", royalBlue),
      ("IP Addresses", "${s["ip_addresses"] ?? 0}", const Color(0xFFEA580C)),
      ("Crypto Wallets", "${s["wallet_addresses"] ?? 0}", const Color(0xFF9333EA)),
      ("Account IDs", "${s["account_ids"] ?? 0}", const Color(0xFF0D9488)),
      ("Top EPRA Total", "${s["highest_score"] ?? 0.0}", const Color(0xFF10B981)),
    ];
    return Wrap(
      spacing: 12,
      runSpacing: 12,
      children: cards.map((c) {
        return Container(
          width: 155,
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(10),
            border: Border.all(color: borderColor),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(c.$1, style: const TextStyle(fontSize: 11.5, color: mutedText, fontWeight: FontWeight.w600)),
              const SizedBox(height: 6),
              Text(c.$2, style: TextStyle(fontSize: 20, fontWeight: FontWeight.w900, color: c.$3)),
            ],
          ),
        );
      }).toList(),
    );
  }

  Widget _buildFilterChips() {
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: _entityFilters.map((f) {
        final selected = _selectedEntityTypeFilter == f;
        return ChoiceChip(
          label: Text(f),
          selected: selected,
          selectedColor: royalBlue,
          labelStyle: TextStyle(
            color: selected ? Colors.white : navy,
            fontWeight: FontWeight.w600,
            fontSize: 11.5,
          ),
          onSelected: (_) {
            setState(() => _selectedEntityTypeFilter = f);
            _loadAllCaseAnalytics();
          },
        );
      }).toList(),
    );
  }

  Widget _buildRankedEntitiesList() {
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
          const Text("Ranked Possible Suspect Entities", style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800, color: navy)),
          const SizedBox(height: 12),
          if (_entities.isEmpty)
            const Padding(
              padding: EdgeInsets.all(14),
              child: Text(
                "No extracted suspect/entity identifiers found yet. Upload readable evidence (.eml, .txt, .log, .csv, .json) and click 'Run Suspect Ranking'.",
                style: TextStyle(color: mutedText),
              ),
            )
          else
            ..._entities.map((e) {
              final sid = e["suspect_id"]?.toString() ?? "";
              final etype = e["entity_type"]?.toString() ?? "OTHER";
              final col = _entityColor(etype);
              final conf = double.tryParse(e["confidence_score"]?.toString() ?? "");

              return InkWell(
                onTap: () => _loadEntityDetail(sid),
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
                        child: Text("#${e["rank"] ?? "-"}", style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 12)),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(e["suspect_name"]?.toString() ?? sid, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5, color: navy)),
                            const SizedBox(height: 3),
                            Text(
                              "ID: $sid  |  Linked Evidence: ${e["linked_evidence_count"] ?? 0}  |  Recurrence: ${conf != null ? conf.toStringAsFixed(2) : '-'}",
                              style: const TextStyle(fontSize: 11.5, color: mutedText),
                            ),
                          ],
                        ),
                      ),
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.end,
                        children: [
                          Text("Score: ${e["total_epra_score"] ?? 0.0}", style: const TextStyle(fontSize: 14.5, fontWeight: FontWeight.w900, color: navy)),
                          const SizedBox(height: 4),
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                            decoration: BoxDecoration(color: col.withOpacity(0.12), borderRadius: BorderRadius.circular(6)),
                            child: Text(etype, style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w800, color: col)),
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

  Widget _buildEntityDetailCard() {
    final d = _selectedEntityDetail!;
    final linked = (d["linked_evidence"] as List?)
            ?.whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList() ??
        [];
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: royalBlue.withOpacity(0.45)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            "Possible Entity Detail: ${d["suspect_name"]} (${d["entity_type"]}) — Rank #${d["rank"]}",
            style: const TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800, color: navy),
          ),
          const SizedBox(height: 6),
          Text(
            "Total EPRA Score: ${d["total_epra_score"]}  |  Confidence: ${d["confidence_score"] ?? '-'}  |  Verification Required (Candidate Only)",
            style: const TextStyle(fontSize: 12, color: royalBlue, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 10),
          ...linked.map((ev) => Text(
                "• ${ev["evidence_id"]} (${ev["file_name"]}) [${ev["file_type"]}] — EPRA: ${ev["epra_score"] ?? 'Pending'} (${ev["priority"] ?? 'PENDING'})",
                style: const TextStyle(fontSize: 12, color: navy),
              )),
        ],
      ),
    );
  }

  Widget _buildRelationshipGraphSection() {
    final nodes = _graphNodes;
    final edges = _graphEdges;
    final filteredNodes = _selectedNodeTypeFilter == "ALL"
        ? nodes
        : nodes
            .where((n) => (n["display_type"]?.toString() ?? "").toLowerCase() == _selectedNodeTypeFilter.toLowerCase())
            .toList();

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
          Row(
            children: [
              const Expanded(
                child: Text(
                  "Case Relationship Graph",
                  style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: navy),
                ),
              ),
              Text(
                "Nodes: ${nodes.length}  |  Edges: ${edges.length}",
                style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: royalBlue),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: ["ALL", "Case", "Evidence (File)", "Possible Suspect", "Device"].map((cat) {
              final sel = _selectedNodeTypeFilter == cat;
              return ChoiceChip(
                label: Text(cat),
                selected: sel,
                selectedColor: navy,
                labelStyle: TextStyle(color: sel ? Colors.white : navy, fontSize: 11, fontWeight: FontWeight.w600),
                onSelected: (_) => setState(() => _selectedNodeTypeFilter = cat),
              );
            }).toList(),
          ),
          const SizedBox(height: 12),
          if (nodes.length >= 2) ...[
            Row(
              children: [
                Expanded(
                  child: DropdownButtonFormField<String>(
                    value: _pathSourceId,
                    decoration: const InputDecoration(labelText: "Path From", border: OutlineInputBorder(), isDense: true),
                    items: nodes.map((n) {
                      final id = n["id"]?.toString() ?? "";
                      return DropdownMenuItem(value: id, child: Text("${n["label"]} ($id)", overflow: TextOverflow.ellipsis));
                    }).toList(),
                    onChanged: (v) => setState(() => _pathSourceId = v),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: DropdownButtonFormField<String>(
                    value: _pathTargetId,
                    decoration: const InputDecoration(labelText: "Path To", border: OutlineInputBorder(), isDense: true),
                    items: nodes.map((n) {
                      final id = n["id"]?.toString() ?? "";
                      return DropdownMenuItem(value: id, child: Text("${n["label"]} ($id)", overflow: TextOverflow.ellipsis));
                    }).toList(),
                    onChanged: (v) => setState(() => _pathTargetId = v),
                  ),
                ),
                const SizedBox(width: 8),
                ElevatedButton(
                  onPressed: _findingPath ? null : _findGraphPath,
                  style: ElevatedButton.styleFrom(backgroundColor: navy, foregroundColor: Colors.white),
                  child: const Text("Trace Path"),
                ),
              ],
            ),
            if (_pathResult != null) ...[
              const SizedBox(height: 8),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(color: const Color(0xFFEFF6FF), borderRadius: BorderRadius.circular(8)),
                child: Text(
                  _pathResult!["relationship_path"]?.toString() ?? _pathResult!["message"]?.toString() ?? "No path",
                  style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: navy),
                ),
              ),
            ],
            const SizedBox(height: 12),
          ],
          const Text("Graph Nodes", style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: navy)),
          const SizedBox(height: 6),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: filteredNodes.map((n) {
              final isSuspect = n["is_possible_suspect"] == true;
              return Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                decoration: BoxDecoration(
                  color: isSuspect ? const Color(0xFFFEF2F2) : const Color(0xFFF8FAFC),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(color: isSuspect ? const Color(0xFFFCA5A5) : borderColor),
                ),
                child: Text(
                  "[${n["display_type"]}] ${n["label"]} (${n["id"]})",
                  style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: isSuspect ? const Color(0xFFB91C1C) : navy),
                ),
              );
            }).toList(),
          ),
          const SizedBox(height: 12),
          const Text("Forensic Relationships", style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: navy)),
          const SizedBox(height: 6),
          if (edges.isEmpty)
            const Text("No relationships established yet.", style: TextStyle(fontSize: 12, color: mutedText))
          else
            ...edges.map((e) => Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Text(
                    "• ${e["source_id"]} --(${e["relationship"]})--> ${e["target_id"]}  [Conf: ${(double.tryParse(e["confidence"]?.toString() ?? "1") ?? 1).toStringAsFixed(2)} | ${e["source_type"]}]",
                    style: const TextStyle(fontSize: 11.5, color: navy),
                  ),
                )),
        ],
      ),
    );
  }
}
