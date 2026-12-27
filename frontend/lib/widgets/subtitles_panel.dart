import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api_client.dart';
import '../models.dart';
import 'confirm_dialog.dart';

class SubtitlesPanel extends StatefulWidget {
  const SubtitlesPanel({
    super.key,
    required this.api,
    required this.project,
    required this.surfaceColor,
    required this.subtleColor,
    required this.borderColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
    required this.onProjectUpdated,
  });

  final StudioApiClient api;
  final StudioProject project;
  final Color surfaceColor;
  final Color subtleColor;
  final Color borderColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;
  final ValueChanged<StudioProject> onProjectUpdated;

  @override
  State<SubtitlesPanel> createState() => _SubtitlesPanelState();
}

class _SubtitlesPanelState extends State<SubtitlesPanel> {
  bool _expanded = false;
  bool _busy = false;
  bool _showAllCues = false;
  String? _status;
  String? _error;
  List<SubtitleCue> _cues = <SubtitleCue>[];
  Map<String, String> _speakerColors = <String, String>{};
  bool _styleDirty = false;

  late TextEditingController _fontCtrl;
  late TextEditingController _sizeCtrl;
  late TextEditingController _colorCtrl;
  late TextEditingController _outlineColorCtrl;
  late TextEditingController _outlineWidthCtrl;
  late bool _boxEnabled;
  late bool _speakerPrefix;
  late String _position;

  @override
  void initState() {
    super.initState();
    _syncStyleControllers();
  }

  void _syncStyleControllers() {
    final s = widget.project.subtitleStyle;
    _fontCtrl =
        TextEditingController(text: (s['font_family'] ?? 'Segoe UI').toString());
    _sizeCtrl = TextEditingController(text: (s['font_size'] ?? 40).toString());
    _colorCtrl =
        TextEditingController(text: (s['primary_color'] ?? '#FFFFFF').toString());
    _outlineColorCtrl =
        TextEditingController(text: (s['outline_color'] ?? '#000000').toString());
    _outlineWidthCtrl =
        TextEditingController(text: (s['outline_width'] ?? 2).toString());
    _boxEnabled = s['box_enabled'] == true;
    _speakerPrefix = s['include_speaker_prefix'] == true;
    _position = (s['position'] ?? 'bottom').toString();
    if (!const <String>['bottom', 'middle', 'top'].contains(_position)) {
      _position = 'bottom';
    }
    _speakerColors = <String, String>{};
    final rawColors = s['speaker_colors'];
    if (rawColors is Map) {
      rawColors.forEach((k, v) {
        final name = k.toString().trim();
        final color = v.toString().trim();
        if (name.isNotEmpty && color.isNotEmpty) {
          _speakerColors[name] = color;
        }
      });
    }
    _styleDirty = false;
  }

  @override
  void didUpdateWidget(covariant SubtitlesPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.project.id != widget.project.id) {
      _fontCtrl.dispose();
      _sizeCtrl.dispose();
      _colorCtrl.dispose();
      _outlineColorCtrl.dispose();
      _outlineWidthCtrl.dispose();
      _syncStyleControllers();
      _cues = <SubtitleCue>[];
      _status = null;
      _error = null;
      if (_expanded) {
        _loadCues();
      }
    }
  }

  @override
  void dispose() {
    _fontCtrl.dispose();
    _sizeCtrl.dispose();
    _colorCtrl.dispose();
    _outlineColorCtrl.dispose();
    _outlineWidthCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadCues() async {
    try {
      final list = await widget.api.listSubtitles(widget.project.id);
      if (!mounted) {
        return;
      }
      setState(() {
        _cues = list;
        _error = null;
      });
    } catch (e) {
      if (mounted) {
        setState(() => _error = e.toString());
      }
    }
  }

  Future<void> _autoGenerate() async {
    setState(() {
      _busy = true;
      _error = null;
      _status = null;
    });
    try {
      final list = await widget.api.generateSubtitles(
        projectId: widget.project.id,
        includeSpeakerPrefix: _speakerPrefix,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _cues = list;
        _status = 'Generated ${list.length} subtitle cue(s).';
      });
    } catch (e) {
      if (mounted) {
        setState(() => _error = e.toString());
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _saveStyle() async {
    setState(() {
      _busy = true;
      _error = null;
      _status = null;
    });
    try {
      final updated = await widget.api.updateExportSettings(
        projectId: widget.project.id,
        settings: <String, dynamic>{
          'subtitle_style': <String, dynamic>{
            'font_family': _fontCtrl.text.trim().isEmpty
                ? 'Segoe UI'
                : _fontCtrl.text.trim(),
            'font_size': int.tryParse(_sizeCtrl.text.trim()) ?? 40,
            'primary_color': _colorCtrl.text.trim().isEmpty
                ? '#FFFFFF'
                : _colorCtrl.text.trim(),
            'outline_color': _outlineColorCtrl.text.trim().isEmpty
                ? '#000000'
                : _outlineColorCtrl.text.trim(),
            'outline_width': int.tryParse(_outlineWidthCtrl.text.trim()) ?? 2,
            'box_enabled': _boxEnabled,
            'include_speaker_prefix': _speakerPrefix,
            'position': _position,
            'speaker_colors': _speakerColors,
          },
        },
      );
      widget.onProjectUpdated(updated);
      if (mounted) {
        setState(() {
          _styleDirty = false;
          _status = 'Subtitle styling saved.';
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() => _error = e.toString());
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _editCueDialog(SubtitleCue cue) async {
    final textCtrl = TextEditingController(text: cue.text);
    final speakerCtrl = TextEditingController(text: cue.speaker ?? '');
    final startCtrl =
        TextEditingController(text: cue.startSeconds.toStringAsFixed(2));
    final endCtrl =
        TextEditingController(text: cue.endSeconds.toStringAsFixed(2));
    String pos = cue.position;

    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialog) => AlertDialog(
          backgroundColor: widget.surfaceColor,
          title: Text('Edit Cue (Scene ${cue.sceneNumber})'),
          content: SizedBox(
            width: 420,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                TextField(
                  controller: speakerCtrl,
                  decoration:
                      const InputDecoration(labelText: 'Speaker (optional)'),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: textCtrl,
                  maxLines: 3,
                  decoration: const InputDecoration(labelText: 'Subtitle text'),
                ),
                const SizedBox(height: 8),
                Row(
                  children: <Widget>[
                    Expanded(
                      child: TextField(
                        controller: startCtrl,
                        keyboardType: TextInputType.number,
                        decoration:
                            const InputDecoration(labelText: 'Start (s)'),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: TextField(
                        controller: endCtrl,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(labelText: 'End (s)'),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: DropdownButtonFormField<String>(
                        initialValue: pos,
                        decoration:
                            const InputDecoration(labelText: 'Position'),
                        items: const <String>['bottom', 'middle', 'top']
                            .map(
                              (p) => DropdownMenuItem<String>(
                                value: p,
                                child: Text(p),
                              ),
                            )
                            .toList(),
                        onChanged: (v) {
                          if (v != null) {
                            setDialog(() => pos = v);
                          }
                        },
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
          actions: <Widget>[
            OutlinedButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.of(ctx).pop(true),
              child: const Text('Save Cue'),
            ),
          ],
        ),
      ),
    );

    if (ok == true && mounted) {
      try {
        await widget.api.updateSubtitleCue(
          projectId: widget.project.id,
          cueId: cue.id,
          updates: <String, dynamic>{
            'speaker': speakerCtrl.text.trim().isEmpty
                ? null
                : speakerCtrl.text.trim(),
            'text': textCtrl.text.trim(),
            'start_seconds': double.tryParse(startCtrl.text.trim()) ?? cue.startSeconds,
            'end_seconds': double.tryParse(endCtrl.text.trim()) ?? cue.endSeconds,
            'position': pos,
          },
        );
        await _loadCues();
      } catch (e) {
        if (mounted) {
          setState(() => _error = e.toString());
        }
      }
    }

    textCtrl.dispose();
    speakerCtrl.dispose();
    startCtrl.dispose();
    endCtrl.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: widget.surfaceColor,
        border: Border.all(color: widget.borderColor),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          InkWell(
            onTap: () {
              setState(() => _expanded = !_expanded);
              if (_expanded) {
                _loadCues();
              }
            },
            child: Row(
              children: <Widget>[
                Icon(
                  _expanded ? Icons.expand_less : Icons.expand_more,
                  size: 18,
                  color: widget.secondaryColor,
                ),
                const SizedBox(width: 6),
                Text(
                  'SUBTITLES — SRT / ASS & STYLING (${_cues.length})',
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 1.0,
                    color: widget.secondaryColor,
                  ),
                ),
                if (_styleDirty)
                  Container(
                    margin: const EdgeInsets.only(left: 8),
                    padding: const EdgeInsets.symmetric(
                      horizontal: 6,
                      vertical: 2,
                    ),
                    decoration: BoxDecoration(
                      border: Border.all(color: widget.inkColor),
                      borderRadius: BorderRadius.circular(3),
                    ),
                    child: Text(
                      'Unsaved',
                      style: TextStyle(
                        fontSize: 9,
                        fontWeight: FontWeight.w700,
                        color: widget.inkColor,
                      ),
                    ),
                  ),
                const Spacer(),
                OutlinedButton.icon(
                  onPressed: _busy ? null : _autoGenerate,
                  icon: const Icon(Icons.subtitles_outlined, size: 14),
                  label: const Text('Auto-Generate'),
                ),
              ],
            ),
          ),
          if (_expanded) ...<Widget>[
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                SizedBox(
                  width: 120,
                  child: TextField(
                    controller: _fontCtrl,
                    onChanged: (_) => setState(() => _styleDirty = true),
                    decoration: const InputDecoration(
                      labelText: 'Font',
                      isDense: true,
                    ),
                  ),
                ),
                SizedBox(
                  width: 68,
                  child: TextField(
                    controller: _sizeCtrl,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(
                      labelText: 'Size',
                      isDense: true,
                    ),
                  ),
                ),
                SizedBox(
                  width: 88,
                  child: TextField(
                    controller: _colorCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Color',
                      isDense: true,
                    ),
                  ),
                ),
                SizedBox(
                  width: 88,
                  child: TextField(
                    controller: _outlineColorCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Outline',
                      isDense: true,
                    ),
                  ),
                ),
                SizedBox(
                  width: 66,
                  child: TextField(
                    controller: _outlineWidthCtrl,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(
                      labelText: 'Border',
                      isDense: true,
                    ),
                  ),
                ),
                SizedBox(
                  width: 124,
                  child: DropdownButtonFormField<String>(
                    initialValue: _position,
                    isExpanded: true,
                    decoration: const InputDecoration(
                      labelText: 'Position',
                      isDense: true,
                    ),
                    items: const <String>['bottom', 'middle', 'top']
                        .map(
                          (p) => DropdownMenuItem<String>(
                            value: p,
                            child: Text(p, style: const TextStyle(fontSize: 12)),
                          ),
                        )
                        .toList(),
                    onChanged: (v) {
                      if (v != null) {
                        setState(() => _position = v);
                      }
                    },
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 6,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                FilterChip(
                  label: const Text('Background Box', style: TextStyle(fontSize: 11)),
                  selected: _boxEnabled,
                  onSelected: (v) => setState(() => _boxEnabled = v),
                  selectedColor: widget.inkColor,
                  labelStyle: TextStyle(
                    color: _boxEnabled ? widget.surfaceColor : widget.inkColor,
                  ),
                  backgroundColor: widget.subtleColor,
                  side: BorderSide(color: widget.borderColor),
                  visualDensity: VisualDensity.compact,
                ),
                FilterChip(
                  label: const Text('Speaker Prefix', style: TextStyle(fontSize: 11)),
                  selected: _speakerPrefix,
                  onSelected: (v) => setState(() => _speakerPrefix = v),
                  selectedColor: widget.inkColor,
                  labelStyle: TextStyle(
                    color:
                        _speakerPrefix ? widget.surfaceColor : widget.inkColor,
                  ),
                  backgroundColor: widget.subtleColor,
                  side: BorderSide(color: widget.borderColor),
                  visualDensity: VisualDensity.compact,
                ),
                FilledButton(
                  onPressed: _busy ? null : _saveStyle,
                  child: const Text('Save Style'),
                ),
                OutlinedButton.icon(
                  onPressed: () async {
                    await Clipboard.setData(
                      ClipboardData(
                        text: widget.api.subtitleExportUrl(widget.project.id, 'srt'),
                      ),
                    );
                    if (mounted) {
                      setState(() => _status = 'Copied SRT download URL.');
                    }
                  },
                  icon: const Icon(Icons.copy, size: 14),
                  label: const Text('SRT URL'),
                ),
                OutlinedButton.icon(
                  onPressed: () async {
                    await Clipboard.setData(
                      ClipboardData(
                        text: widget.api.subtitleExportUrl(widget.project.id, 'ass'),
                      ),
                    );
                    if (mounted) {
                      setState(() => _status = 'Copied ASS download URL.');
                    }
                  },
                  icon: const Icon(Icons.copy, size: 14),
                  label: const Text('ASS URL'),
                ),
              ],
            ),
            if (_cues.isEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 10),
                child: Text(
                  'No subtitle cues yet. Click Auto-Generate to build timed cues from dialogue & narration.',
                  style: TextStyle(fontSize: 11, color: widget.mutedColor),
                ),
              )
            else ...<Widget>[
              const SizedBox(height: 10),
              Builder(builder: (_) {
                final speakers = <String>{
                  ..._cues
                      .map((c) => c.speaker?.trim() ?? '')
                      .where((s) => s.isNotEmpty),
                  ..._speakerColors.keys,
                }.toList()
                  ..sort();
                if (speakers.isEmpty) {
                  return const SizedBox.shrink();
                }
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      'PER-SPEAKER ASS COLORS',
                      style: TextStyle(
                        fontSize: 10,
                        fontWeight: FontWeight.w700,
                        letterSpacing: 0.9,
                        color: widget.secondaryColor,
                      ),
                    ),
                    const SizedBox(height: 6),
                    Wrap(
                      spacing: 8,
                      runSpacing: 6,
                      children: <Widget>[
                        for (final spk in speakers)
                          SizedBox(
                            width: 150,
                            child: TextFormField(
                              key: ValueKey<String>(
                                'spk-color-${widget.project.id}-$spk-${_speakerColors[spk] ?? ''}',
                              ),
                              initialValue: _speakerColors[spk] ?? '#FFFFFF',
                              decoration: InputDecoration(
                                labelText: spk,
                                hintText: '#RRGGBB',
                                isDense: true,
                              ),
                              onChanged: (v) {
                                _speakerColors[spk] = v.trim();
                                if (!_styleDirty) {
                                  setState(() => _styleDirty = true);
                                }
                              },
                            ),
                          ),
                      ],
                    ),
                    const SizedBox(height: 8),
                  ],
                );
              }),
              Wrap(
                spacing: 8,
                runSpacing: 4,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: <Widget>[
                  Text(
                    _showAllCues || _cues.length <= 40
                        ? 'Showing ${_cues.length} of ${_cues.length} cue(s)'
                        : 'Showing 40 of ${_cues.length} cues',
                    style: TextStyle(
                      fontSize: 10,
                      fontFamily: 'monospace',
                      color: widget.mutedColor,
                    ),
                  ),
                  if (_cues.length > 40)
                    TextButton(
                      onPressed: () =>
                          setState(() => _showAllCues = !_showAllCues),
                      child: Text(
                        _showAllCues
                            ? 'Show First 40'
                            : 'Show All (${_cues.length})',
                      ),
                    ),
                ],
              ),
              const SizedBox(height: 4),
              for (final cue
                  in (_showAllCues ? _cues : _cues.take(40)))
                Container(
                  margin: const EdgeInsets.only(top: 5),
                  padding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 6,
                  ),
                  decoration: BoxDecoration(
                    color: widget.subtleColor,
                    border: Border.all(color: widget.borderColor),
                    borderRadius: BorderRadius.circular(4),
                  ),
                  child: Row(
                    children: <Widget>[
                      Expanded(
                        child: Text(
                          'S${cue.sceneNumber} '
                          '${cue.startSeconds.toStringAsFixed(1)}s–${cue.endSeconds.toStringAsFixed(1)}s '
                          '${cue.speaker != null ? '[${cue.speaker}] ' : ''}'
                          '${cue.text}',
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 11,
                            color: widget.inkColor,
                          ),
                        ),
                      ),
                      IconButton(
                        tooltip: 'Edit cue',
                        onPressed: () => _editCueDialog(cue),
                        icon: const Icon(Icons.edit_outlined, size: 15),
                        color: widget.inkColor,
                        visualDensity: VisualDensity.compact,
                      ),
                      IconButton(
                        tooltip: 'Delete cue',
                        onPressed: () async {
                          final ok = await showConfirmDialog(
                            context,
                            title: 'Delete Subtitle Cue',
                            message:
                                'Remove cue "${cue.text}" from Scene ${cue.sceneNumber}?',
                          );
                          if (!ok || !mounted) {
                            return;
                          }
                          await widget.api.deleteSubtitleCue(
                            projectId: widget.project.id,
                            cueId: cue.id,
                          );
                          await _loadCues();
                        },
                        icon: const Icon(Icons.delete_outline, size: 15),
                        color: widget.secondaryColor,
                        visualDensity: VisualDensity.compact,
                      ),
                    ],
                  ),
                ),
            ],
            if (_busy)
              const Padding(
                padding: EdgeInsets.only(top: 8),
                child: LinearProgressIndicator(minHeight: 2),
              ),
            if (_status != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  _status!,
                  style: TextStyle(fontSize: 11, color: widget.secondaryColor),
                ),
              ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  _error!,
                  style: TextStyle(fontSize: 11, color: widget.inkColor),
                ),
              ),
          ],
        ],
      ),
    );
  }
}
