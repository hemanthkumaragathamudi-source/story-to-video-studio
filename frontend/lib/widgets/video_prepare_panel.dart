import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import 'confirm_dialog.dart';

class VideoPreparePanel extends StatefulWidget {
  const VideoPreparePanel({
    super.key,
    required this.api,
    required this.projectId,
    required this.sceneId,
    this.sceneNumber,
    required this.surfaceColor,
    required this.subtleColor,
    required this.borderColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
    this.defaultDurationSeconds,
    this.initiallyExpanded = false,
    this.onRenderLocal,
    this.onPreviewStaged,
    this.onStagedClipChanged,
    this.initialStagedClip,
  });

  final StudioApiClient api;
  final String projectId;
  final int sceneId;
  final int? sceneNumber;
  final Color surfaceColor;
  final Color subtleColor;
  final Color borderColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;
  final double? defaultDurationSeconds;
  final bool initiallyExpanded;
  final VoidCallback? onRenderLocal;
  final ValueChanged<StagedClipInfo>? onPreviewStaged;
  final VoidCallback? onStagedClipChanged;
  final StagedClipInfo? initialStagedClip;

  @override
  State<VideoPreparePanel> createState() => _VideoPreparePanelState();
}

class _VideoPreparePanelState extends State<VideoPreparePanel> {
  final TextEditingController _negPromptCtrl = TextEditingController();
  final TextEditingController _durCtrl = TextEditingController();
  bool _expanded = false;
  bool _busy = false;
  bool _useCharMemory = true;
  String _providerId = 'ffmpeg';
  String _runwayModel = 'gen4_turbo';
  String _generationMode = 'image_to_video';
  VideoPrepareResult? _result;
  String? _error;
  StagedClipInfo? _stagedClip;
  bool _stagedBusy = false;
  String? _stagedMessage;

  @override
  void initState() {
    super.initState();
    _expanded = widget.initiallyExpanded;
    _stagedClip = widget.initialStagedClip;
    if (widget.defaultDurationSeconds != null) {
      _durCtrl.text = widget.defaultDurationSeconds!.toStringAsFixed(0);
    }
    if (widget.initialStagedClip == null && widget.sceneNumber != null) {
      _loadStagedClip();
    }
  }

  Future<void> _loadStagedClip() async {
    final sn = widget.sceneNumber;
    if (sn == null) return;
    try {
      final info = await widget.api.getStagedClip(widget.projectId, sn);
      if (mounted) {
        setState(() => _stagedClip = info.exists ? info : null);
      }
    } catch (_) {
      // Quietly skip when offline or endpoint unavailable in legacy tests.
    }
  }

  Future<void> _acceptStaged() async {
    final sn = widget.sceneNumber ?? _stagedClip?.sceneNumber;
    if (sn == null) return;
    setState(() {
      _stagedBusy = true;
      _stagedMessage = null;
    });
    try {
      await widget.api.acceptStagedClip(widget.projectId, sn);
      if (!mounted) return;
      setState(() {
        _stagedClip = null;
        _stagedBusy = false;
        _stagedMessage = 'Accepted staged clip into active scene clip.';
      });
      widget.onStagedClipChanged?.call();
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _stagedBusy = false;
        _stagedMessage = 'Accept failed: $e';
      });
    }
  }

  Future<void> _rejectStaged() async {
    final sn = widget.sceneNumber ?? _stagedClip?.sceneNumber;
    if (sn == null) return;
    final confirmed = await showConfirmDialog(
      context,
      title: 'Reject Staged Clip',
      message:
          'Delete the staged paid clip for Scene $sn? Your active scene clip will not be modified.',
      confirmLabel: 'Reject',
      cancelLabel: 'Cancel',
    );
    if (!confirmed || !mounted) return;
    setState(() {
      _stagedBusy = true;
      _stagedMessage = null;
    });
    try {
      await widget.api.rejectStagedClip(widget.projectId, sn);
      if (!mounted) return;
      setState(() {
        _stagedClip = null;
        _stagedBusy = false;
        _stagedMessage = 'Rejected and removed staged clip.';
      });
      widget.onStagedClipChanged?.call();
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _stagedBusy = false;
        _stagedMessage = 'Reject failed: $e';
      });
    }
  }

  static String _formatBytes(int bytes) {
    if (bytes < 1024) return '$bytes B';
    if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(1)} KB';
    return '${(bytes / (1024 * 1024)).toStringAsFixed(2)} MB';
  }

  @override
  void dispose() {
    _negPromptCtrl.dispose();
    _durCtrl.dispose();
    super.dispose();
  }

  Future<void> _prepare() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final dur = double.tryParse(_durCtrl.text.trim());
      final res = await widget.api.prepareSceneVideo(
        projectId: widget.projectId,
        sceneId: widget.sceneId,
        providerId: _providerId,
        generationMode: _generationMode,
        durationSeconds: dur,
        negativePrompt: _negPromptCtrl.text.trim(),
        useCharacterMemory: _useCharMemory,
        model: _providerId == 'runway' ? _runwayModel : null,
      );
      if (mounted) {
        setState(() => _result = res);
      }
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Prepare failed: $e');
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final res = _result;
    return Container(
      margin: const EdgeInsets.only(top: 8),
      decoration: BoxDecoration(
        color: widget.subtleColor,
        border: Border.all(color: widget.borderColor),
        borderRadius: BorderRadius.circular(4),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          if (_stagedClip != null && _stagedClip!.exists)
            _buildStagedBanner(_stagedClip!),
          if (_stagedMessage != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(10, 6, 10, 0),
              child: Text(
                _stagedMessage!,
                style: TextStyle(fontSize: 10, color: widget.inkColor),
              ),
            ),
          InkWell(
            onTap: () => setState(() => _expanded = !_expanded),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
              child: Row(
                children: <Widget>[
                  Icon(
                    _expanded
                        ? Icons.keyboard_arrow_down
                        : Icons.keyboard_arrow_right,
                    size: 16,
                    color: widget.secondaryColor,
                  ),
                  const SizedBox(width: 4),
                  Text(
                    'REFERENCE-GUIDED VIDEO PREPARE (DRY RUN \$0.00)',
                    style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 0.8,
                      color: widget.secondaryColor,
                    ),
                  ),
                ],
              ),
            ),
          ),
          if (_expanded)
            Padding(
              padding: const EdgeInsets.fromLTRB(10, 0, 10, 10),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: <Widget>[
                      SizedBox(
                        width: 145,
                        child: DropdownButtonFormField<String>(
                          initialValue: _providerId,
                          isExpanded: true,
                          isDense: true,
                          decoration:
                              const InputDecoration(labelText: 'Provider'),
                          items: kVideoPrepareProviders
                              .map(
                                (p) => DropdownMenuItem<String>(
                                  value: p,
                                  child: Text(p,
                                      style: const TextStyle(fontSize: 11)),
                                ),
                              )
                              .toList(),
                          onChanged: _busy
                              ? null
                              : (v) {
                                  if (v != null && v != _providerId) {
                                    setState(() {
                                      _providerId = v;
                                      _result = null;
                                      _error = null;
                                    });
                                  }
                                },
                        ),
                      ),
                      if (_providerId == 'runway')
                        SizedBox(
                          width: 135,
                          child: DropdownButtonFormField<String>(
                            initialValue: _runwayModel,
                            isExpanded: true,
                            isDense: true,
                            decoration:
                                const InputDecoration(labelText: 'Model'),
                            items: kRunwayModels
                                .map(
                                  (m) => DropdownMenuItem<String>(
                                    value: m,
                                    child: Text(m,
                                        style: const TextStyle(fontSize: 11)),
                                  ),
                                )
                                .toList(),
                            onChanged: _busy
                                ? null
                                : (v) {
                                    if (v != null && v != _runwayModel) {
                                      setState(() {
                                        _runwayModel = v;
                                        _result = null;
                                      });
                                    }
                                  },
                          ),
                        ),
                      SizedBox(
                        width: 155,
                        child: DropdownButtonFormField<String>(
                          initialValue: _generationMode,
                          isExpanded: true,
                          isDense: true,
                          decoration: const InputDecoration(labelText: 'Mode'),
                          items: kVideoGenerationModes
                              .map(
                                (m) => DropdownMenuItem<String>(
                                  value: m,
                                  child: Text(m,
                                      style: const TextStyle(fontSize: 11)),
                                ),
                              )
                              .toList(),
                          onChanged: _busy
                              ? null
                              : (v) {
                                  if (v != null) {
                                    setState(() => _generationMode = v);
                                  }
                                },
                        ),
                      ),
                      SizedBox(
                        width: 90,
                        child: TextField(
                          controller: _durCtrl,
                          enabled: !_busy,
                          keyboardType: TextInputType.number,
                          decoration: const InputDecoration(
                            labelText: 'Duration (s)',
                            isDense: true,
                          ),
                        ),
                      ),
                      SizedBox(
                        width: 185,
                        child: TextField(
                          controller: _negPromptCtrl,
                          enabled: !_busy,
                          decoration: const InputDecoration(
                            labelText: 'Negative prompt (opt)',
                            isDense: true,
                          ),
                        ),
                      ),
                      FilterChip(
                        label: const Text('Use Character Memory',
                            style: TextStyle(fontSize: 10)),
                        selected: _useCharMemory,
                        onSelected: _busy
                            ? null
                            : (v) => setState(() => _useCharMemory = v),
                        visualDensity: VisualDensity.compact,
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    runSpacing: 6,
                    children: <Widget>[
                      OutlinedButton.icon(
                        onPressed: _busy ? null : _prepare,
                        icon: const Icon(Icons.fact_check_outlined, size: 14),
                        label: Text(
                          _busy
                              ? 'Validating...'
                              : 'Prepare / Validate (Dry Run \$0.00)',
                          style: const TextStyle(fontSize: 11),
                        ),
                      ),
                      if (widget.onRenderLocal != null)
                        OutlinedButton.icon(
                          onPressed: widget.onRenderLocal,
                          icon: const Icon(Icons.movie_creation_outlined,
                              size: 14),
                          label: const Text(
                            'Render Local FFmpeg Clip',
                            style: TextStyle(fontSize: 11),
                          ),
                        ),
                    ],
                  ),
                  if (res == null && _providerId == 'veo') ...<Widget>[
                    const SizedBox(height: 6),
                    Text(
                      'Veo 3.1 (BYOK X-Gemini-Key): up to 3 reference images, '
                      'native audio, forces 8s duration with refs. Dry run validates only (\$0.00).',
                      style: TextStyle(fontSize: 10, color: widget.mutedColor),
                    ),
                  ],
                  if (_error != null) ...<Widget>[
                    const SizedBox(height: 6),
                    Text(
                      _error!,
                      style: TextStyle(fontSize: 11, color: widget.inkColor),
                    ),
                  ],
                  if (res != null) ...<Widget>[
                    const SizedBox(height: 10),
                    Wrap(
                      spacing: 6,
                      runSpacing: 4,
                      children: <Widget>[
                        _badge(
                          'multi-ref: ${res.capabilities.supportsMultiReference ? 'yes' : 'no'}',
                        ),
                        _badge(
                          'identity: ${res.capabilities.supportsCharacterIdentity ? 'yes' : 'no'}',
                        ),
                        _badge(
                          'neg prompt: ${res.capabilities.supportsNegativePrompt ? 'yes' : 'no'}',
                        ),
                        _badge(
                          'max refs: ${res.capabilities.maxReferenceImages}',
                        ),
                        if (res.capabilities.supportsNativeAudio)
                          _badge('native audio: yes'),
                        if (res.capabilities.supportsLastFrame)
                          _badge('last frame: yes'),
                        if (res.capabilities.supportedResolutions.isNotEmpty)
                          _badge(
                            'res: ${res.capabilities.supportedResolutions.join('/')}',
                          ),
                        if (res.capabilities.referenceForcesDuration != null)
                          _badge(
                            'forces ${res.capabilities.referenceForcesDuration}s w/ refs',
                          ),
                        _badge(
                          'est: \$${res.estimatedCostUsd.toStringAsFixed(2)}',
                        ),
                        if (res.model != null && res.model!.isNotEmpty)
                          _badge('model: ${res.model}'),
                        if (res.requiresPaidApproval)
                          _badge('requires paid approval'),
                        if (res.blockedByOffline)
                          _badge('blocked: offline'),
                        if (res.blockedByProductionMode)
                          _badge('blocked: mode'),
                        if (res.wouldExceedBudget)
                          _badge('blocked: budget'),
                      ],
                    ),
                    if (!res.capabilities.supportsMultiReference) ...<Widget>[
                      const SizedBox(height: 6),
                      Text(
                        'No multi-reference AI video provider is currently enabled. '
                        'Local FFmpeg Ken Burns animates a static keyframe only (not AI video generation).',
                        style:
                            TextStyle(fontSize: 10, color: widget.mutedColor),
                      ),
                    ],
                    if (res.capabilities.referenceForcesDuration != null &&
                        res.referenceImagePaths.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 6),
                      Text(
                        'Duration note: ${res.providerId} forces '
                        '${res.capabilities.referenceForcesDuration}s when reference images are attached '
                        '(${res.referenceImagePaths.length} ref(s) included).',
                        style: TextStyle(
                          fontSize: 10,
                          color: widget.secondaryColor,
                        ),
                      ),
                    ],
                    if (res.requiresPaidApproval ||
                        res.blockedByOffline ||
                        res.blockedByProductionMode ||
                        res.wouldExceedBudget) ...<Widget>[
                      const SizedBox(height: 6),
                      Text(
                        _buildGuardSummary(res),
                        style: TextStyle(
                          fontSize: 10,
                          fontWeight: FontWeight.w600,
                          color: widget.inkColor,
                        ),
                      ),
                    ],
                    if (res.validation.errors.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 6),
                      for (final err in res.validation.errors)
                        Text(
                          '• ERROR: $err',
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w600,
                            color: widget.inkColor,
                          ),
                        ),
                    ],
                    if (res.validation.warnings.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 4),
                      for (final w in res.validation.warnings)
                        Text(
                          '• WARN: $w',
                          style: TextStyle(
                            fontSize: 10,
                            color: widget.secondaryColor,
                          ),
                        ),
                    ],
                    if (res.validation.fallbackSuggestion != null) ...<Widget>[
                      const SizedBox(height: 4),
                      Text(
                        'Fallback: ${res.validation.fallbackSuggestion}',
                        style: TextStyle(
                          fontSize: 10,
                          color: widget.secondaryColor,
                        ),
                      ),
                    ],
                  ],
                ],
              ),
            ),
        ],
      ),
    );
  }

  Widget _buildStagedBanner(StagedClipInfo info) {
    final durLabel = info.durationSeconds != null
        ? '${info.durationSeconds!.toStringAsFixed(1)}s'
        : '—';
    return Container(
      margin: const EdgeInsets.fromLTRB(8, 8, 8, 0),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: widget.surfaceColor,
        border: Border.all(color: widget.inkColor, width: 1.0),
        borderRadius: BorderRadius.circular(4),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            'STAGED CLIP PENDING APPROVAL',
            style: TextStyle(
              fontSize: 10,
              fontWeight: FontWeight.w700,
              letterSpacing: 0.8,
              color: widget.inkColor,
            ),
          ),
          const SizedBox(height: 4),
          Wrap(
            spacing: 6,
            runSpacing: 4,
            children: <Widget>[
              _badge('provider: ${info.provider ?? 'paid'}'),
              if (info.model != null) _badge('model: ${info.model}'),
              _badge('dur: $durLabel'),
              _badge('size: ${_formatBytes(info.sizeBytes)}'),
              _badge('est: \$${info.estimatedCostUsd.toStringAsFixed(2)}'),
            ],
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: <Widget>[
              if (widget.onPreviewStaged != null)
                OutlinedButton.icon(
                  onPressed: _stagedBusy
                      ? null
                      : () => widget.onPreviewStaged!(info),
                  icon: const Icon(Icons.play_arrow, size: 14),
                  label: const Text('Preview', style: TextStyle(fontSize: 11)),
                ),
              FilledButton.icon(
                onPressed: _stagedBusy ? null : _acceptStaged,
                icon: const Icon(Icons.check, size: 14),
                label: Text(
                  _stagedBusy ? 'Working...' : 'Accept Clip',
                  style: const TextStyle(fontSize: 11),
                ),
              ),
              OutlinedButton.icon(
                onPressed: _stagedBusy ? null : _rejectStaged,
                icon: const Icon(Icons.close, size: 14),
                label: const Text('Reject', style: TextStyle(fontSize: 11)),
              ),
            ],
          ),
        ],
      ),
    );
  }

  String _buildGuardSummary(VideoPrepareResult res) {
    final reasons = <String>[];
    if (res.requiresPaidApproval) reasons.add('paid approval required');
    if (res.blockedByProductionMode) reasons.add('switch to Premium mode');
    if (res.blockedByOffline) reasons.add('disable Offline mode');
    if (res.wouldExceedBudget) reasons.add('exceeds project budget');
    return 'Dry-run only (no charge): \$${res.estimatedCostUsd.toStringAsFixed(2)} est. '
        '— ${reasons.join(' · ')}.';
  }

  Widget _badge(String text) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
      decoration: BoxDecoration(
        color: widget.surfaceColor,
        border: Border.all(color: widget.borderColor),
        borderRadius: BorderRadius.circular(3),
      ),
      child: Text(
        text,
        style: TextStyle(
          fontSize: 9,
          fontFamily: 'monospace',
          color: widget.inkColor,
        ),
      ),
    );
  }
}
