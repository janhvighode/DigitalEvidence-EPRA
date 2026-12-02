import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import '../../services/api_service.dart';
import '../../utils/query_image_picker.dart';

enum _CbirTabMode { imageBased, textBased, multiModal }

class CbirWorkingTab extends StatefulWidget {
  final dynamic initialCaseId;

  const CbirWorkingTab({super.key, this.initialCaseId});

  @override
  State<CbirWorkingTab> createState() => _CbirWorkingTabState();
}

class _CbirWorkingTabState extends State<CbirWorkingTab> {
  final ApiService _apiService = ApiService();
  final TextEditingController _textQueryController = TextEditingController();

  static const Color navy = Color(0xFF071B33);
  static const Color royalBlue = Color(0xFF0875F5);
  static const Color mutedText = Color(0xFF64748B);
  static const Color borderColor = Color(0xFFE2E8F0);

  bool _loadingCases = true;
  bool _loadingImages = false;
  bool _runningCbir = false;
  bool _runningTextCbir = false;
  bool _loadingMultimodal = false;
  bool _runningMultimodal = false;

  _CbirTabMode _mode = _CbirTabMode.imageBased;
  int _topK = 5;

  String? _errorMessage;
  List<Map<String, dynamic>> _cases = [];
  dynamic _selectedCaseId;

  List<Map<String, dynamic>> _eligibleImages = [];
  String _selectedCategoryFilter = "All";
  String? _selectedEvidenceId;
  Map<String, dynamic>? _cbirResult;
  Uint8List? _uploadedQueryBytes;
  String? _uploadedQueryFilename;

  Map<String, dynamic>? _textCbirResult;

  List<Map<String, dynamic>> _multimodalItems = [];
  String _selectedModalityFilter = "ALL";
  String? _selectedMultiModalEvidenceId;
  Map<String, dynamic>? _multimodalResult;

  final Map<String, Uint8List> _imageCache = {};

  static const List<String> _categories = [
    "All",
    "Persons",
    "Laptops",
    "Mobiles",
    "Vehicles",
    "Weapons",
    "Documents",
    "Crime Scene",
  ];

  static const List<String> _modalities = [
    "ALL",
    "IMAGE",
    "DOCUMENT",
    "SPREADSHEET",
    "COMMUNICATION",
    "VIDEO",
    "AUDIO",
    "DATABASE",
  ];

  @override
  void initState() {
    super.initState();
    _selectedCaseId = widget.initialCaseId;
    _loadCases();
  }

  @override
  void dispose() {
    _textQueryController.dispose();
    super.dispose();
  }

  Future<void> _loadCases() async {
    setState(() {
      _loadingCases = true;
      _errorMessage = null;
    });

    try {
      if (_selectedCaseId != null) {
        setState(() => _loadingCases = false);
        await _loadCaseData();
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
          await _loadCaseData();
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

  Future<void> _loadEligibleImages() async {
    if (_selectedCaseId == null) return;
    setState(() {
      _loadingImages = true;
      _errorMessage = null;
      _cbirResult = null;
    });

    try {
      final res = await _apiService.getCaseCbirEligibleImages(_selectedCaseId);
      if (res.statusCode == 200) {
        final data = jsonDecode(res.body);
        final items = (data["eligible_images"] as List?)
                ?.whereType<Map>()
                .map((e) => Map<String, dynamic>.from(e))
                .toList() ??
            [];
        if (!mounted) return;
        setState(() {
          _eligibleImages = items;
          _selectedEvidenceId = items.isNotEmpty ? items.first["evidence_id"]?.toString() : null;
          _loadingImages = false;
        });
        for (final item in items) {
          final evId = item["evidence_id"]?.toString();
          if (evId != null) {
            _prefetchImage(_selectedCaseId, evId);
          }
        }
      } else {
        if (!mounted) return;
        setState(() {
          _errorMessage = "Failed to fetch case images (${res.statusCode})";
          _loadingImages = false;
        });
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = "Error loading images: $e";
        _loadingImages = false;
      });
    }
  }

  Future<void> _prefetchImage(dynamic caseId, String evidenceId) async {
    final key = "${caseId}_$evidenceId";
    if (_imageCache.containsKey(key)) return;
    try {
      final res = await _apiService.getEvidenceImagePreview(caseId, evidenceId);
      if (res.statusCode == 200 && mounted) {
        setState(() {
          _imageCache[key] = res.bodyBytes;
        });
      }
    } catch (_) {}
  }

  Future<void> _runCbirSearch() async {
    if (_selectedCaseId == null || _selectedEvidenceId == null) return;
    setState(() {
      _runningCbir = true;
      _errorMessage = null;
      _uploadedQueryBytes = null;
      _uploadedQueryFilename = null;
    });

    try {
      final res = await _apiService.compareCaseCbirImage(
        _selectedCaseId,
        _selectedEvidenceId!,
        topK: _topK,
      );
      if (res.statusCode == 200) {
        final data = jsonDecode(res.body);
        if (!mounted) return;
        setState(() {
          _cbirResult = data is Map<String, dynamic> ? data : null;
          _runningCbir = false;
        });
      } else {
        String detail = "CBIR comparison failed (${res.statusCode})";
        try {
          final err = jsonDecode(res.body);
          if (err is Map && err["detail"] != null) {
            detail = err["detail"].toString();
          }
        } catch (_) {}
        if (!mounted) return;
        setState(() {
          _errorMessage = detail;
          _runningCbir = false;
        });
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = "CBIR request error: $e";
        _runningCbir = false;
      });
    }
  }

  Future<void> _uploadAndSearchQueryImage() async {
    if (_selectedCaseId == null) return;
    try {
      final picked = await pickQueryImageFile(context);
      if (picked == null || !mounted) return;

      setState(() {
        _runningCbir = true;
        _errorMessage = null;
        _uploadedQueryBytes = picked.bytes;
        _uploadedQueryFilename = picked.fileName;
      });

      final streamed = await _apiService.searchCaseCbirByUpload(
        _selectedCaseId,
        picked.bytes,
        picked.fileName,
        category: _selectedCategoryFilter == "All" ? null : _selectedCategoryFilter,
        topK: _topK,
      );
      final bodyStr = await streamed.stream.bytesToString();
      if (!mounted) return;

      if (streamed.statusCode == 200) {
        final data = jsonDecode(bodyStr);
        setState(() {
          _cbirResult = data is Map<String, dynamic> ? data : null;
          _runningCbir = false;
        });
      } else {
        String detail = "Uploaded image search failed (${streamed.statusCode})";
        try {
          final err = jsonDecode(bodyStr);
          if (err is Map && err["detail"] != null) {
            detail = err["detail"].toString();
          }
        } catch (_) {}
        setState(() {
          _errorMessage = detail;
          _runningCbir = false;
        });
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = "Query image upload error: $e";
        _runningCbir = false;
      });
    }
  }

  Future<void> _runTextCbirSearch() async {
    if (_selectedCaseId == null) return;
    final query = _textQueryController.text.trim();
    if (query.isEmpty) {
      setState(() {
        _errorMessage = "Please enter a natural-language image search query.";
      });
      return;
    }

    setState(() {
      _runningTextCbir = true;
      _errorMessage = null;
    });

    try {
      final res = await _apiService.searchCaseCbirByText(
        _selectedCaseId,
        query,
        category: _selectedCategoryFilter == "All" ? null : _selectedCategoryFilter,
        topK: _topK,
      );
      if (!mounted) return;

      if (res.statusCode == 200) {
        final data = jsonDecode(res.body);
        setState(() {
          _textCbirResult = data is Map<String, dynamic> ? data : null;
          _runningTextCbir = false;
        });
      } else {
        String detail = "Text semantic CBIR failed (${res.statusCode})";
        try {
          final err = jsonDecode(res.body);
          if (err is Map && err["detail"] != null) {
            detail = err["detail"].toString();
          }
        } catch (_) {}
        setState(() {
          _errorMessage = detail;
          _runningTextCbir = false;
        });
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = "Semantic text CBIR error: $e";
        _runningTextCbir = false;
      });
    }
  }

  Future<void> _loadCaseData() async {
    setState(() {
      _textCbirResult = null;
    });
    await Future.wait([
      _loadEligibleImages(),
      _loadMultimodalEligible(),
    ]);
  }

  Future<void> _loadMultimodalEligible() async {
    if (_selectedCaseId == null) return;
    setState(() {
      _loadingMultimodal = true;
      _multimodalResult = null;
    });

    try {
      final res = await _apiService.getCaseRetrievalEligible(_selectedCaseId);
      if (res.statusCode == 200) {
        final data = jsonDecode(res.body);
        final items = (data["items"] as List?)
                ?.whereType<Map>()
                .map((e) => Map<String, dynamic>.from(e))
                .toList() ??
            [];
        if (!mounted) return;
        setState(() {
          _multimodalItems = items;
          _selectedMultiModalEvidenceId =
              items.isNotEmpty ? items.first["evidence_id"]?.toString() : null;
          _loadingMultimodal = false;
        });
      } else {
        if (!mounted) return;
        setState(() {
          _loadingMultimodal = false;
        });
      }
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _loadingMultimodal = false;
      });
    }
  }

  Future<void> _runMultimodalSearch() async {
    if (_selectedCaseId == null || _selectedMultiModalEvidenceId == null) return;
    setState(() {
      _runningMultimodal = true;
      _errorMessage = null;
    });

    try {
      final res = await _apiService.searchCaseMultimodal(
        _selectedCaseId,
        _selectedMultiModalEvidenceId!,
        targetModality: _selectedModalityFilter == "ALL" ? null : _selectedModalityFilter,
        topK: 10,
      );
      if (res.statusCode == 200) {
        final data = jsonDecode(res.body);
        if (!mounted) return;
        setState(() {
          _multimodalResult = data is Map<String, dynamic> ? data : null;
          _runningMultimodal = false;
        });
      } else {
        String detail = "Multi-modal search failed (${res.statusCode})";
        try {
          final err = jsonDecode(res.body);
          if (err is Map && err["detail"] != null) {
            detail = err["detail"].toString();
          }
        } catch (_) {}
        if (!mounted) return;
        setState(() {
          _errorMessage = detail;
          _runningMultimodal = false;
        });
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errorMessage = "Multi-modal search error: $e";
        _runningMultimodal = false;
      });
    }
  }

  List<Map<String, dynamic>> get _filteredMultimodalItems {
    if (_selectedModalityFilter == "ALL") return _multimodalItems;
    return _multimodalItems
        .where((e) =>
            (e["modality"]?.toString() ?? "").toUpperCase() ==
            _selectedModalityFilter.toUpperCase())
        .toList();
  }

  IconData _modalityIcon(String modality) {
    switch (modality.toUpperCase()) {
      case "IMAGE":
        return Icons.image_outlined;
      case "DOCUMENT":
        return Icons.description_outlined;
      case "SPREADSHEET":
        return Icons.table_chart_outlined;
      case "COMMUNICATION":
        return Icons.email_outlined;
      case "LOG":
        return Icons.receipt_long_outlined;
      case "VIDEO":
        return Icons.videocam_outlined;
      case "AUDIO":
        return Icons.audiotrack_outlined;
      case "DATABASE":
        return Icons.storage_outlined;
      case "ARCHIVE":
        return Icons.folder_zip_outlined;
      case "EXECUTABLE":
        return Icons.terminal_outlined;
      default:
        return Icons.insert_drive_file_outlined;
    }
  }

  List<Map<String, dynamic>> get _filteredImages {
    if (_selectedCategoryFilter == "All") return _eligibleImages;
    return _eligibleImages
        .where((e) =>
            (e["category"]?.toString() ?? "").toLowerCase() ==
            _selectedCategoryFilter.toLowerCase())
        .toList();
  }

  Widget _buildThumbnail(dynamic caseId, String? evidenceId, {double size = 68}) {
    final key = "${caseId}_$evidenceId";
    final bytes = evidenceId != null ? _imageCache[key] : null;
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: const Color(0xFFF1F5F9),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: borderColor),
      ),
      clipBehavior: Clip.antiAlias,
      child: bytes != null
          ? Image.memory(bytes, fit: BoxFit.cover)
          : const Icon(Icons.image_outlined, color: mutedText),
    );
  }

  Color _classificationColor(String cls) {
    final c = cls.toLowerCase();
    if (c.contains("exact duplicate") || c.contains("very strong")) {
      return const Color(0xFF10B981);
    }
    if (c.contains("strong") || c.contains("possible")) {
      return royalBlue;
    }
    if (c.contains("weak")) {
      return const Color(0xFFF59E0B);
    }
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
          if (_errorMessage != null) _buildErrorBanner(_errorMessage!),
          if (_loadingCases)
            const Center(child: Padding(padding: EdgeInsets.all(32), child: CircularProgressIndicator()))
          else if (_mode == _CbirTabMode.multiModal) ...[
            _buildMultimodalModalityChips(),
            const SizedBox(height: 14),
            _buildMultimodalSelectionCard(),
            const SizedBox(height: 18),
            if (_runningMultimodal)
              const Center(child: Padding(padding: EdgeInsets.all(28), child: CircularProgressIndicator()))
            else if (_multimodalResult != null)
              _buildMultimodalResultsSection(),
          ] else if (_mode == _CbirTabMode.textBased) ...[
            _buildCategoryChips(),
            const SizedBox(height: 14),
            _buildTextSearchCard(),
            const SizedBox(height: 18),
            if (_runningTextCbir)
              const Center(child: Padding(padding: EdgeInsets.all(28), child: CircularProgressIndicator()))
            else if (_textCbirResult != null)
              _buildTextResultsSection(),
          ] else ...[
            _buildCategoryChips(),
            const SizedBox(height: 14),
            _buildQuerySelectionCard(),
            const SizedBox(height: 18),
            if (_runningCbir)
              const Center(child: Padding(padding: EdgeInsets.all(28), child: CircularProgressIndicator()))
            else if (_cbirResult != null)
              _buildResultsSection(),
          ],
        ],
      ),
    );
  }

  Widget _buildHeaderCard() {
    final String titleText;
    final String subtitleText;
    final IconData headerIcon;

    switch (_mode) {
      case _CbirTabMode.textBased:
        titleText = "Dual-Mode CBIR — Text-Based Semantic Image Search";
        subtitleText =
            "Natural-language semantic image-text matching (CLIP embeddings) strictly within the authorized selected case.";
        headerIcon = Icons.manage_search_rounded;
        break;
      case _CbirTabMode.multiModal:
        titleText = "Unified Multi-Modal Evidence Retrieval";
        subtitleText =
            "Cross-format retrieval across Images, PDF/Office Docs, Spreadsheets, Logs/Emails, Video, Audio, and Databases.";
        headerIcon = Icons.hub_outlined;
        break;
      case _CbirTabMode.imageBased:
        titleText = "Dual-Mode CBIR — Visual Image-Based Retrieval";
        subtitleText =
            "110,464-dim multi-signal visual matching (Grayscale, Canny Edge, ORB, BGR Histogram) & Semantic Score (SI) generation.";
        headerIcon = Icons.image_search_rounded;
        break;
    }

    return Container(
      padding: const EdgeInsets.all(18),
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
              Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: royalBlue.withOpacity(0.1),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Icon(
                  headerIcon,
                  color: royalBlue,
                  size: 26,
                ),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      titleText,
                      style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800, color: navy),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      subtitleText,
                      style: const TextStyle(fontSize: 12.5, color: mutedText),
                    ),
                  ],
                ),
              ),
              if (_mode != _CbirTabMode.multiModal) ...[
                const SizedBox(width: 10),
                SizedBox(
                  width: 110,
                  child: DropdownButtonFormField<int>(
                    value: _topK,
                    decoration: const InputDecoration(
                      labelText: "Top-K",
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                    items: const [
                      DropdownMenuItem(value: 5, child: Text("Top-5")),
                      DropdownMenuItem(value: 10, child: Text("Top-10")),
                      DropdownMenuItem(value: 20, child: Text("Top-20")),
                    ],
                    onChanged: (val) {
                      if (val != null) {
                        setState(() => _topK = val);
                      }
                    },
                  ),
                ),
              ],
              if (_cases.isNotEmpty && widget.initialCaseId == null) ...[
                const SizedBox(width: 10),
                SizedBox(
                  width: 220,
                  child: DropdownButtonFormField<dynamic>(
                    value: _selectedCaseId,
                    decoration: const InputDecoration(
                      labelText: "Select Case",
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                    items: _cases.map((c) {
                      final id = c["case_id"] ?? c["id"];
                      return DropdownMenuItem(value: id, child: Text(id.toString()));
                    }).toList(),
                    onChanged: (val) {
                      setState(() => _selectedCaseId = val);
                      _loadCaseData();
                    },
                  ),
                ),
              ],
            ],
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              ChoiceChip(
                label: const Text("A. Image-Based Search"),
                selected: _mode == _CbirTabMode.imageBased,
                selectedColor: royalBlue,
                labelStyle: TextStyle(
                  color: _mode == _CbirTabMode.imageBased ? Colors.white : navy,
                  fontWeight: FontWeight.w700,
                  fontSize: 12,
                ),
                onSelected: (_) => setState(() {
                  _mode = _CbirTabMode.imageBased;
                  _errorMessage = null;
                }),
              ),
              ChoiceChip(
                label: const Text("B. Text-Based Search"),
                selected: _mode == _CbirTabMode.textBased,
                selectedColor: royalBlue,
                labelStyle: TextStyle(
                  color: _mode == _CbirTabMode.textBased ? Colors.white : navy,
                  fontWeight: FontWeight.w700,
                  fontSize: 12,
                ),
                onSelected: (_) => setState(() {
                  _mode = _CbirTabMode.textBased;
                  _errorMessage = null;
                }),
              ),
              ChoiceChip(
                label: const Text("Unified Multi-Modal Retrieval"),
                selected: _mode == _CbirTabMode.multiModal,
                selectedColor: royalBlue,
                labelStyle: TextStyle(
                  color: _mode == _CbirTabMode.multiModal ? Colors.white : navy,
                  fontWeight: FontWeight.w700,
                  fontSize: 12,
                ),
                onSelected: (_) {
                  setState(() {
                    _mode = _CbirTabMode.multiModal;
                    _errorMessage = null;
                  });
                  if (_multimodalItems.isEmpty && _selectedCaseId != null && !_loadingMultimodal) {
                    _loadMultimodalEligible();
                  }
                },
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildCategoryChips() {
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: _categories.map((cat) {
        final selected = _selectedCategoryFilter == cat;
        return ChoiceChip(
          label: Text(cat),
          selected: selected,
          selectedColor: royalBlue,
          labelStyle: TextStyle(
            color: selected ? Colors.white : navy,
            fontWeight: FontWeight.w600,
            fontSize: 12,
          ),
          onSelected: (_) => setState(() => _selectedCategoryFilter = cat),
        );
      }).toList(),
    );
  }

  Widget _buildQuerySelectionCard() {
    final items = _filteredImages;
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
          Wrap(
            spacing: 10,
            runSpacing: 10,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              const Text(
                "Case Image Evidence (Select Stored Image or Upload Query Image)",
                style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800, color: navy),
              ),
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  OutlinedButton.icon(
                    onPressed: (_selectedCaseId == null || _runningCbir) ? null : _uploadAndSearchQueryImage,
                    icon: const Icon(Icons.upload_file_rounded, size: 18),
                    label: Text(
                      _uploadedQueryFilename != null
                          ? "Query: $_uploadedQueryFilename"
                          : "Upload Query Image",
                    ),
                    style: OutlinedButton.styleFrom(
                      foregroundColor: navy,
                      side: const BorderSide(color: borderColor),
                    ),
                  ),
                  const SizedBox(width: 10),
                  ElevatedButton.icon(
                    onPressed: (_selectedEvidenceId == null || _runningCbir) ? null : _runCbirSearch,
                    icon: const Icon(Icons.search_rounded, size: 18),
                    label: Text("Run CBIR Top-$_topK Search"),
                    style: ElevatedButton.styleFrom(
                      backgroundColor: royalBlue,
                      foregroundColor: Colors.white,
                    ),
                  ),
                ],
              ),
            ],
          ),
          const SizedBox(height: 12),
          if (_loadingImages)
            const Center(child: Padding(padding: EdgeInsets.all(20), child: CircularProgressIndicator()))
          else if (items.isEmpty)
            const Padding(
              padding: EdgeInsets.all(16),
              child: Text("No eligible image evidence found in this case/category.", style: TextStyle(color: mutedText)),
            )
          else
            Wrap(
              spacing: 12,
              runSpacing: 12,
              children: items.map((item) {
                final evId = item["evidence_id"]?.toString() ?? "";
                final isSelected = evId == _selectedEvidenceId;
                return InkWell(
                  onTap: () => setState(() => _selectedEvidenceId = evId),
                  child: Container(
                    width: 230,
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: isSelected ? const Color(0xFFEFF6FF) : const Color(0xFFF8FAFC),
                      borderRadius: BorderRadius.circular(10),
                      border: Border.all(
                        color: isSelected ? royalBlue : borderColor,
                        width: isSelected ? 1.8 : 1.0,
                      ),
                    ),
                    child: Row(
                      children: [
                        _buildThumbnail(_selectedCaseId, evId, size: 54),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(evId, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 12.5, color: navy)),
                              Text(
                                item["file_name"]?.toString() ?? "",
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(fontSize: 11.5, color: mutedText),
                              ),
                              const SizedBox(height: 4),
                              Container(
                                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                                decoration: BoxDecoration(
                                  color: Colors.white,
                                  borderRadius: BorderRadius.circular(4),
                                  border: Border.all(color: borderColor),
                                ),
                                child: Text(
                                  item["category"]?.toString() ?? "Image",
                                  style: const TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: royalBlue),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                );
              }).toList(),
            ),
        ],
      ),
    );
  }

  Widget _buildResultsSection() {
    final res = _cbirResult!;
    final qId = res["query_evidence_id"]?.toString() ?? "-";
    final qFile = res["query_filename"]?.toString() ?? _uploadedQueryFilename ?? "-";
    final qCat = res["query_category"]?.toString() ?? "Image";
    final siScore = res["semantic_score"];
    final retrievalMethod = res["retrieval_method"]?.toString() ?? "CBIR 110,464-dim Multi-Signal Fusion";
    final matches = (res["matches"] as List?)
            ?.whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList() ??
        [];

    final Widget queryPreviewWidget = _uploadedQueryBytes != null
        ? Container(
            width: 78,
            height: 78,
            decoration: BoxDecoration(
              color: const Color(0xFFF1F5F9),
              borderRadius: BorderRadius.circular(8),
              border: Border.all(color: borderColor),
            ),
            clipBehavior: Clip.antiAlias,
            child: Image.memory(_uploadedQueryBytes!, fit: BoxFit.cover),
          )
        : _buildThumbnail(_selectedCaseId, qId, size: 78);

    return Container(
      padding: const EdgeInsets.all(18),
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
              queryPreviewWidget,
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text("Query Evidence: $qId ($qFile)", style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: navy)),
                    const SizedBox(height: 4),
                    Text(
                      "Category: $qCat  |  Candidates Compared: ${res["candidates_compared"] ?? 0}  |  Method: $retrievalMethod",
                      style: const TextStyle(fontSize: 12.5, color: mutedText),
                    ),
                  ],
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                decoration: BoxDecoration(
                  color: const Color(0xFFEFF6FF),
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: const Color(0xFFBFDBFE)),
                ),
                child: Column(
                  children: [
                    const Text("CBIR Semantic Score (SI)", style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: mutedText)),
                    const SizedBox(height: 2),
                    Text(
                      siScore != null ? (double.tryParse(siScore.toString())?.toStringAsFixed(4) ?? siScore.toString()) : "Unavailable",
                      style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w900, color: royalBlue),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          Text("Top-$_topK Similar Matching Images", style: const TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800, color: navy)),
          const SizedBox(height: 10),
          if (matches.isEmpty)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: const Color(0xFFF8FAFC),
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: borderColor),
              ),
              child: Text(
                res["message"]?.toString() ?? "No matching images found in this case.",
                style: const TextStyle(color: mutedText),
              ),
            )
          else
            ...matches.map((m) {
              final cId = m["evidence_id"]?.toString() ?? "";
              final cCat = m["category"]?.toString() ?? "Image";
              final simPct = m["similarity_percentage"] ??
                  m["relevance_percentage"] ??
                  ((double.tryParse(m["similarity"]?.toString() ?? "0") ?? 0) * 100);
              final semScore = m["semantic_score"];
              final clsLabel = m["classification"]?.toString() ?? "Match";
              final methodLabel = m["retrieval_method"]?.toString() ?? retrievalMethod;
              final explanationText = m["explanation"]?.toString() ?? m["reason"]?.toString() ?? "";
              final clsColor = _classificationColor(clsLabel);

              return Container(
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
                      child: Text("#${m["rank"] ?? "-"}", style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 12)),
                    ),
                    const SizedBox(width: 10),
                    _buildThumbnail(_selectedCaseId, cId, size: 64),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text("$cId  •  ${m["file_name"] ?? ""}", style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13, color: navy)),
                          const SizedBox(height: 3),
                          Text("Category: $cCat  |  Method: $methodLabel", style: const TextStyle(fontSize: 12, color: mutedText)),
                          const SizedBox(height: 4),
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                            decoration: BoxDecoration(
                              color: clsColor.withOpacity(0.1),
                              borderRadius: BorderRadius.circular(6),
                            ),
                            child: Text(clsLabel, style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: clsColor)),
                          ),
                          if (explanationText.isNotEmpty) ...[
                            const SizedBox(height: 4),
                            Text(explanationText, style: const TextStyle(fontSize: 11.5, color: mutedText)),
                          ],
                        ],
                      ),
                    ),
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: [
                        Text(
                          "${(double.tryParse(simPct.toString()) ?? 0).toStringAsFixed(2)}%",
                          style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w900, color: navy),
                        ),
                        Text(
                          "Semantic: ${semScore != null ? (double.tryParse(semScore.toString())?.toStringAsFixed(4) ?? semScore) : '-'}",
                          style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: royalBlue),
                        ),
                      ],
                    ),
                  ],
                ),
              );
            }),
          if (res["forensic_notice"] != null) ...[
            const SizedBox(height: 8),
            Text(res["forensic_notice"].toString(), style: const TextStyle(fontSize: 11, color: mutedText, fontStyle: FontStyle.italic)),
          ],
        ],
      ),
    );
  }

  Widget _buildTextSearchCard() {
    const List<String> sampleQueries = [
      "Find a black laptop with a broken screen.",
      "smartphone with cracked glass screen",
      "parked vehicle evidence",
      "handgun firearm weapon",
      "printed forensic document page",
      "indoor crime scene room",
    ];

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
          const Text(
            "Natural-Language Image Search (Semantic CLIP Image-Text Matching)",
            style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800, color: navy),
          ),
          const SizedBox(height: 4),
          Text(
            "Describes visual attributes, objects, damage, or scene details across ${_eligibleImages.length} case images (${_selectedCategoryFilter == "All" ? "all categories" : _selectedCategoryFilter}).",
            style: const TextStyle(fontSize: 12, color: mutedText),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _textQueryController,
                  onSubmitted: (_) => _runTextCbirSearch(),
                  decoration: InputDecoration(
                    hintText: "e.g., Find a black laptop with a broken screen.",
                    prefixIcon: const Icon(Icons.text_fields_rounded, color: royalBlue),
                    suffixIcon: IconButton(
                      icon: const Icon(Icons.clear_rounded, size: 18),
                      onPressed: () {
                        _textQueryController.clear();
                        setState(() => _textCbirResult = null);
                      },
                    ),
                    border: OutlineInputBorder(borderRadius: BorderRadius.circular(10)),
                    isDense: true,
                  ),
                ),
              ),
              const SizedBox(width: 12),
              ElevatedButton.icon(
                onPressed: (_selectedCaseId == null || _runningTextCbir) ? null : _runTextCbirSearch,
                icon: const Icon(Icons.manage_search_rounded, size: 18),
                label: Text("Search Top-$_topK"),
                style: ElevatedButton.styleFrom(
                  backgroundColor: royalBlue,
                  foregroundColor: Colors.white,
                  padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: sampleQueries.map((q) {
              return ActionChip(
                label: Text(q, style: const TextStyle(fontSize: 11.5, color: navy)),
                backgroundColor: const Color(0xFFF8FAFC),
                side: const BorderSide(color: borderColor),
                onPressed: () {
                  _textQueryController.text = q;
                  _runTextCbirSearch();
                },
              );
            }).toList(),
          ),
        ],
      ),
    );
  }

  Widget _buildTextResultsSection() {
    final res = _textCbirResult!;
    final statusStr = (res["status"]?.toString() ?? "").toLowerCase();
    final procStatus = (res["processing_status"]?.toString() ?? "").toUpperCase();
    final isUnavailable = statusStr == "unavailable" || procStatus == "MODEL_UNAVAILABLE";
    final matches = (res["matches"] as List?)
            ?.whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList() ??
        [];
    final skipped = (res["invalid_skipped"] as List?)
            ?.whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList() ??
        [];
    final siScore = res["semantic_score"];

    return Container(
      padding: const EdgeInsets.all(18),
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
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: isUnavailable ? const Color(0xFFFEF2F2) : const Color(0xFFEFF6FF),
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: isUnavailable ? const Color(0xFFFECACA) : const Color(0xFFBFDBFE)),
                ),
                child: Icon(
                  isUnavailable ? Icons.warning_amber_rounded : Icons.image_search_rounded,
                  color: isUnavailable ? const Color(0xFFB91C1C) : royalBlue,
                  size: 28,
                ),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      "Text Query: \"${res["query_text"] ?? ""}\"",
                      style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: navy),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      "Method: ${res["retrieval_method"] ?? "CLIP Image-Text Embedding"}  |  "
                      "Compared: ${res["candidates_compared"] ?? 0} images  |  "
                      "Time: ${res["retrieval_time_ms"] ?? "-"} ms",
                      style: const TextStyle(fontSize: 12, color: mutedText),
                    ),
                  ],
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                decoration: BoxDecoration(
                  color: const Color(0xFFEFF6FF),
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: const Color(0xFFBFDBFE)),
                ),
                child: Column(
                  children: [
                    const Text("Top Relevance (SI)", style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: mutedText)),
                    const SizedBox(height: 2),
                    Text(
                      siScore != null ? (double.tryParse(siScore.toString())?.toStringAsFixed(4) ?? siScore.toString()) : "Unavailable",
                      style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w900, color: royalBlue),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          if (isUnavailable)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: const Color(0xFFFFFBEB),
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: const Color(0xFFFDE68A)),
              ),
              child: Text(
                "Semantic Image-Text Model Unavailable ($procStatus): ${res["message"] ?? "CLIP embeddings cannot be computed right now."}",
                style: const TextStyle(color: Color(0xFF92400E), fontWeight: FontWeight.w600, fontSize: 12.5),
              ),
            )
          else if (matches.isEmpty)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: const Color(0xFFF8FAFC),
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: borderColor),
              ),
              child: Text(
                res["message"]?.toString() ?? "No eligible image evidence matched in this case.",
                style: const TextStyle(color: mutedText),
              ),
            )
          else ...[
            Text("Ranked Semantic Image Matches (Top ${matches.length})", style: const TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800, color: navy)),
            const SizedBox(height: 10),
            ...matches.map((m) {
              final cId = m["evidence_id"]?.toString() ?? "";
              final cCat = m["category"]?.toString() ?? "Image";
              final relPct = m["relevance_percentage"] ??
                  ((double.tryParse(m["relevance_score"]?.toString() ?? "0") ?? 0) * 100);
              final relScore = m["relevance_score"];
              final rawCos = m["raw_clip_cosine"];
              final clsLabel = m["classification"]?.toString() ?? "Semantic Match";
              final clsColor = _classificationColor(clsLabel);

              return Container(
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
                      child: Text("#${m["rank"] ?? "-"}", style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 12)),
                    ),
                    const SizedBox(width: 10),
                    _buildThumbnail(_selectedCaseId, cId, size: 64),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text("$cId  •  ${m["file_name"] ?? ""}", style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13, color: navy)),
                          const SizedBox(height: 3),
                          Text(
                            "Category: $cCat  |  Method: ${m["retrieval_method"] ?? "CLIP ViT-B/32"}",
                            style: const TextStyle(fontSize: 11.5, color: royalBlue, fontWeight: FontWeight.w600),
                          ),
                          const SizedBox(height: 4),
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                            decoration: BoxDecoration(
                              color: clsColor.withOpacity(0.1),
                              borderRadius: BorderRadius.circular(6),
                            ),
                            child: Text(clsLabel, style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: clsColor)),
                          ),
                          if (m["explanation"] != null) ...[
                            const SizedBox(height: 4),
                            Text(m["explanation"].toString(), style: const TextStyle(fontSize: 11.5, color: mutedText)),
                          ],
                        ],
                      ),
                    ),
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: [
                        Text(
                          "${(double.tryParse(relPct.toString()) ?? 0).toStringAsFixed(2)}%",
                          style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w900, color: navy),
                        ),
                        Text(
                          "Score: ${relScore != null ? (double.tryParse(relScore.toString())?.toStringAsFixed(4) ?? relScore) : '-'}",
                          style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: royalBlue),
                        ),
                        if (rawCos != null)
                          Text(
                            "CLIP cos: ${double.tryParse(rawCos.toString())?.toStringAsFixed(4) ?? rawCos}",
                            style: const TextStyle(fontSize: 10.5, color: mutedText),
                          ),
                      ],
                    ),
                  ],
                ),
              );
            }),
          ],
          if (skipped.isNotEmpty) ...[
            const SizedBox(height: 12),
            const Text("Skipped Invalid / Unsupported Images", style: TextStyle(fontSize: 13, fontWeight: FontWeight.w800, color: navy)),
            const SizedBox(height: 6),
            ...skipped.map((s) => Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Text(
                    "• ${s["evidence_id"]} (${s["file_name"]}) — ${s["reason"]}",
                    style: const TextStyle(fontSize: 11.5, color: mutedText),
                  ),
                )),
          ],
          if (res["forensic_notice"] != null) ...[
            const SizedBox(height: 8),
            Text(res["forensic_notice"].toString(), style: const TextStyle(fontSize: 11, color: mutedText, fontStyle: FontStyle.italic)),
          ],
        ],
      ),
    );
  }

  Widget _buildMultimodalModalityChips() {
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: _modalities.map((mod) {
        final selected = _selectedModalityFilter == mod;
        return ChoiceChip(
          label: Text(mod),
          selected: selected,
          selectedColor: royalBlue,
          labelStyle: TextStyle(
            color: selected ? Colors.white : navy,
            fontWeight: FontWeight.w600,
            fontSize: 12,
          ),
          onSelected: (_) => setState(() => _selectedModalityFilter = mod),
        );
      }).toList(),
    );
  }

  Widget _buildMultimodalSelectionCard() {
    final items = _filteredMultimodalItems;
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
              const Text(
                "Case Multi-Modal Evidence Pool",
                style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800, color: navy),
              ),
              const Spacer(),
              ElevatedButton.icon(
                onPressed: (_selectedMultiModalEvidenceId == null || _runningMultimodal)
                    ? null
                    : _runMultimodalSearch,
                icon: const Icon(Icons.travel_explore_rounded, size: 18),
                label: const Text("Run Multi-Modal Search"),
                style: ElevatedButton.styleFrom(
                  backgroundColor: royalBlue,
                  foregroundColor: Colors.white,
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          if (_loadingMultimodal)
            const Center(child: Padding(padding: EdgeInsets.all(20), child: CircularProgressIndicator()))
          else if (items.isEmpty)
            const Padding(
              padding: EdgeInsets.all(16),
              child: Text("No evidence items found for this case/modality.", style: TextStyle(color: mutedText)),
            )
          else
            Wrap(
              spacing: 12,
              runSpacing: 12,
              children: items.map((item) {
                final evId = item["evidence_id"]?.toString() ?? "";
                final mod = item["modality"]?.toString() ?? "UNKNOWN";
                final isSelected = evId == _selectedMultiModalEvidenceId;
                return InkWell(
                  onTap: () => setState(() => _selectedMultiModalEvidenceId = evId),
                  child: Container(
                    width: 240,
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: isSelected ? const Color(0xFFEFF6FF) : const Color(0xFFF8FAFC),
                      borderRadius: BorderRadius.circular(10),
                      border: Border.all(
                        color: isSelected ? royalBlue : borderColor,
                        width: isSelected ? 1.8 : 1.0,
                      ),
                    ),
                    child: Row(
                      children: [
                        Container(
                          width: 44,
                          height: 44,
                          decoration: BoxDecoration(
                            color: royalBlue.withOpacity(0.1),
                            borderRadius: BorderRadius.circular(8),
                          ),
                          child: Icon(_modalityIcon(mod), color: royalBlue, size: 22),
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(evId, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 12.5, color: navy)),
                              Text(
                                item["file_name"]?.toString() ?? "",
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(fontSize: 11.5, color: mutedText),
                              ),
                              const SizedBox(height: 4),
                              Text(
                                "$mod  •  ${item["category"] ?? mod}",
                                style: const TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: royalBlue),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                );
              }).toList(),
            ),
        ],
      ),
    );
  }

  Widget _buildMultimodalResultsSection() {
    final res = _multimodalResult!;
    final matches = (res["results"] as List?)
            ?.whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList() ??
        [];
    final unscored = (res["unscored_items"] as List?)
            ?.whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList() ??
        [];
    final qStatus = res["query_processing_status"]?.toString() ?? res["status"]?.toString() ?? "MEASURED";

    return Container(
      padding: const EdgeInsets.all(18),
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
              Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: royalBlue.withOpacity(0.1),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Icon(_modalityIcon(res["query_modality"]?.toString() ?? ""), color: royalBlue, size: 28),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      "Query: ${res["query_evidence_id"] ?? "-"} (${res["query_filename"] ?? "-"})",
                      style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: navy),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      "Modality: ${res["query_modality"] ?? "-"}  |  Status: $qStatus  |  Scored: ${res["scored_count"] ?? matches.length}  |  Unscored: ${res["unscored_count"] ?? unscored.length}",
                      style: const TextStyle(fontSize: 12.5, color: mutedText),
                    ),
                  ],
                ),
              ),
            ],
          ),
          if (res["message"] != null) ...[
            const SizedBox(height: 10),
            Text(res["message"].toString(), style: const TextStyle(color: Color(0xFFB45309), fontWeight: FontWeight.w600)),
          ],
          const SizedBox(height: 14),
          const Text("Ranked Related Evidence", style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w800, color: navy)),
          const SizedBox(height: 10),
          if (matches.isEmpty)
            const Text("No comparable scored matches found in this case.", style: TextStyle(color: mutedText))
          else
            ...matches.map((m) {
              final simScore = m["similarity_score"];
              final simPct = m["similarity_percentage"];
              final exactDup = m["sha256_exact_duplicate"] == true;
              return Container(
                margin: const EdgeInsets.only(bottom: 10),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: const Color(0xFFF8FAFC),
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: borderColor),
                ),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                      decoration: BoxDecoration(color: navy, borderRadius: BorderRadius.circular(6)),
                      child: Text("#${m["rank"] ?? "-"}", style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 12)),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            "${m["evidence_id"] ?? "-"}  •  ${m["file_name"] ?? ""}${exactDup ? '  [EXACT SHA-256 DUPLICATE]' : ''}",
                            style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13, color: navy),
                          ),
                          const SizedBox(height: 3),
                          Text(
                            "Type: ${m["evidence_type"] ?? "-"}  |  Category: ${m["category"] ?? "-"}  |  Method: ${m["matching_method"] ?? "-"}",
                            style: const TextStyle(fontSize: 11.5, color: royalBlue, fontWeight: FontWeight.w600),
                          ),
                          if (m["explanation"] != null) ...[
                            const SizedBox(height: 4),
                            Text(m["explanation"].toString(), style: const TextStyle(fontSize: 11.5, color: mutedText)),
                          ],
                        ],
                      ),
                    ),
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: [
                        Text(
                          simPct != null ? "${(double.tryParse(simPct.toString()) ?? 0).toStringAsFixed(2)}%" : "N/A",
                          style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w900, color: navy),
                        ),
                        Text(
                          "Score: ${simScore != null ? (double.tryParse(simScore.toString())?.toStringAsFixed(4) ?? simScore) : '-'} (${m["processing_status"] ?? "-"})",
                          style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: mutedText),
                        ),
                      ],
                    ),
                  ],
                ),
              );
            }),
          if (unscored.isNotEmpty) ...[
            const SizedBox(height: 12),
            const Text("Unscored / Pending / Unsupported Items", style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w800, color: navy)),
            const SizedBox(height: 6),
            ...unscored.map((u) => Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Text(
                    "• ${u["evidence_id"]} (${u["file_name"]}) [${u["evidence_type"]}] — ${u["processing_status"]}: ${u["explanation"] ?? u["matching_method"]}",
                    style: const TextStyle(fontSize: 11.5, color: mutedText),
                  ),
                )),
          ],
          if (res["calibration_note"] != null) ...[
            const SizedBox(height: 10),
            Text(res["calibration_note"].toString(), style: const TextStyle(fontSize: 11, color: mutedText, fontStyle: FontStyle.italic)),
          ],
        ],
      ),
    );
  }

  Widget _buildErrorBanner(String msg) {
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: const Color(0xFFFEF2F2),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: const Color(0xFFFECACA)),
      ),
      child: Text(msg, style: const TextStyle(color: Color(0xFFB91C1C), fontWeight: FontWeight.w600)),
    );
  }
}
