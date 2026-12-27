import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import 'confirm_dialog.dart';

class ShotsSection extends StatefulWidget {
  const ShotsSection({
    super.key,
    required this.api,
    required this.projectId,
    required this.sceneNumber,
    required this.surfaceColor,
    required this.subtleColor,
    required this.borderColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
    required this.onChanged,
  });

  final StudioApiClient api;
  final String projectId;
  final int sceneNumber;
  final Color surfaceColor;
  final Color subtleColor;
  final Color borderColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;
  final VoidCallback onChanged;

  @override
  State<ShotsSection> createState() => _ShotsSectionState();
}

class _ShotsSectionState extends State<ShotsSection> {
  bool _expanded = false;
  bool _loading = false;
  String? _error;
  List<Shot> _shots = <Shot>[];
  final Set<int> _busyIds = <int>{};

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final list = await widget.api.listShots(
        projectId: widget.projectId,
        sceneNumber: widget.sceneNumber,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _shots = list;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) {
        return;
      }
      setState(() {
        _error = e.toString();
        _loading = false;
      });
    }
  }

  Future<void> _addShotDialog() async {
    final descCtrl = TextEditingController();
    final dialogueCtrl = TextEditingController();
    final durCtrl = TextEditingController(text: '3.0');
    String movement = 'zoom_in';
    String transition = 'cut';
    String angle = 'medium shot';
    final selectedVfx = <String>{};

    final created = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialog) => AlertDialog(
          backgroundColor: widget.surfaceColor,
          title: Text('Add Shot to Scene ${widget.sceneNumber}'),
          content: SizedBox(
            width: 460,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  TextField(
                    controller: descCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Shot description',
                    ),
                    maxLines: 2,
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: dialogueCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Dialogue (optional)',
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: durCtrl,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(
                      labelText: 'Duration (seconds)',
                    ),
                  ),
                  const SizedBox(height: 8),
                  DropdownButtonFormField<String>(
                    initialValue: movement,
                    decoration: const InputDecoration(
                      labelText: 'Camera movement',
                    ),
                    items: kCameraMovements
                        .map(
                          (m) => DropdownMenuItem<String>(
                            value: m,
                            child: Text(m),
                          ),
                        )
                        .toList(),
                    onChanged: (v) {
                      if (v != null) {
                        setDialog(() => movement = v);
                      }
                    },
                  ),
                  const SizedBox(height: 8),
                  DropdownButtonFormField<String>(
                    initialValue: transition,
                    decoration: const InputDecoration(labelText: 'Transition'),
                    items: kShotTransitions
                        .map(
                          (t) => DropdownMenuItem<String>(
                            value: t,
                            child: Text(t),
                          ),
                        )
                        .toList(),
                    onChanged: (v) {
                      if (v != null) {
                        setDialog(() => transition = v);
                      }
                    },
                  ),
                  const SizedBox(height: 10),
                  Text(
                    'OPTIONAL ANIME / MANHWA VFX',
                    style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 0.9,
                      color: widget.secondaryColor,
                    ),
                  ),
                  const SizedBox(height: 6),
                  Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    children: <Widget>[
                      for (final fx in kVfxKeys)
                        FilterChip(
                          label: Text(
                            fx,
                            style: const TextStyle(fontSize: 10),
                          ),
                          selected: selectedVfx.contains(fx),
                          onSelected: (on) {
                            setDialog(() {
                              if (on) {
                                selectedVfx.add(fx);
                              } else {
                                selectedVfx.remove(fx);
                              }
                            });
                          },
                          selectedColor: widget.inkColor,
                          labelStyle: TextStyle(
                            color: selectedVfx.contains(fx)
                                ? widget.surfaceColor
                                : widget.inkColor,
                          ),
                          backgroundColor: widget.subtleColor,
                          side: BorderSide(color: widget.borderColor),
                          visualDensity: VisualDensity.compact,
                        ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          actions: <Widget>[
            OutlinedButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.of(ctx).pop(true),
              child: const Text('Add Shot'),
            ),
          ],
        ),
      ),
    );

    if (created == true && mounted) {
      try {
        final effects = <String, bool>{
          for (final fx in selectedVfx) fx: true,
        };
        await widget.api.createShot(
          projectId: widget.projectId,
          sceneNumber: widget.sceneNumber,
          description: descCtrl.text.trim(),
          dialogueText: dialogueCtrl.text.trim().isEmpty
              ? null
              : dialogueCtrl.text.trim(),
          cameraAngle: angle,
          cameraMovement: movement,
          durationSeconds: double.tryParse(durCtrl.text.trim()) ?? 3.0,
          transition: transition,
          effects: effects.isEmpty ? null : effects,
        );
        await _load();
        widget.onChanged();
      } catch (e) {
        if (mounted) {
          setState(() => _error = e.toString());
        }
      }
    }
    descCtrl.dispose();
    dialogueCtrl.dispose();
    durCtrl.dispose();
  }

  Future<void> _moveShot(int index, int delta) async {
    final targetIndex = index + delta;
    if (targetIndex < 0 || targetIndex >= _shots.length) {
      return;
    }
    final reordered = List<Shot>.from(_shots);
    final moved = reordered.removeAt(index);
    reordered.insert(targetIndex, moved);
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final updated = await widget.api.reorderShots(
        projectId: widget.projectId,
        sceneNumber: widget.sceneNumber,
        shotIds: reordered.map((s) => s.id).toList(),
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _shots = updated;
        _loading = false;
      });
      widget.onChanged();
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _loading = false;
        });
      }
    }
  }

  Future<void> _editShotDialog(Shot shot) async {
    final descCtrl = TextEditingController(text: shot.description);
    final dialogueCtrl = TextEditingController(text: shot.dialogueText ?? '');
    final durCtrl =
        TextEditingController(text: shot.durationSeconds.toStringAsFixed(1));
    String movement = kCameraMovements.contains(shot.cameraMovement)
        ? shot.cameraMovement
        : 'zoom_in';
    String transition =
        kShotTransitions.contains(shot.transition) ? shot.transition : 'cut';
    final selectedVfx = Set<String>.from(shot.effects.keys);

    final saved = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialog) => AlertDialog(
          backgroundColor: widget.surfaceColor,
          title: Text('Edit Shot ${shot.shotNumber}'),
          content: SizedBox(
            width: 460,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  TextField(
                    controller: descCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Shot description',
                    ),
                    maxLines: 2,
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: dialogueCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Dialogue (optional)',
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: durCtrl,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(
                      labelText: 'Duration (seconds)',
                    ),
                  ),
                  const SizedBox(height: 8),
                  DropdownButtonFormField<String>(
                    initialValue: movement,
                    isExpanded: true,
                    decoration: const InputDecoration(
                      labelText: 'Camera movement',
                    ),
                    items: kCameraMovements
                        .map(
                          (m) => DropdownMenuItem<String>(
                            value: m,
                            child: Text(m),
                          ),
                        )
                        .toList(),
                    onChanged: (v) {
                      if (v != null) {
                        setDialog(() => movement = v);
                      }
                    },
                  ),
                  const SizedBox(height: 8),
                  DropdownButtonFormField<String>(
                    initialValue: transition,
                    isExpanded: true,
                    decoration: const InputDecoration(labelText: 'Transition'),
                    items: kShotTransitions
                        .map(
                          (t) => DropdownMenuItem<String>(
                            value: t,
                            child: Text(t),
                          ),
                        )
                        .toList(),
                    onChanged: (v) {
                      if (v != null) {
                        setDialog(() => transition = v);
                      }
                    },
                  ),
                  const SizedBox(height: 10),
                  Text(
                    'ANIME / MANHWA VFX',
                    style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 0.9,
                      color: widget.secondaryColor,
                    ),
                  ),
                  const SizedBox(height: 6),
                  Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    children: <Widget>[
                      for (final fx in kVfxKeys)
                        FilterChip(
                          label: Text(fx, style: const TextStyle(fontSize: 10)),
                          selected: selectedVfx.contains(fx),
                          onSelected: (on) {
                            setDialog(() {
                              if (on) {
                                selectedVfx.add(fx);
                              } else {
                                selectedVfx.remove(fx);
                              }
                            });
                          },
                          selectedColor: widget.inkColor,
                          labelStyle: TextStyle(
                            color: selectedVfx.contains(fx)
                                ? widget.surfaceColor
                                : widget.inkColor,
                          ),
                          backgroundColor: widget.subtleColor,
                          side: BorderSide(color: widget.borderColor),
                          visualDensity: VisualDensity.compact,
                        ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          actions: <Widget>[
            OutlinedButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.of(ctx).pop(true),
              child: const Text('Save Shot'),
            ),
          ],
        ),
      ),
    );

    if (saved == true && mounted) {
      await _runShotAction(
        shot.id,
        () => widget.api.updateShot(
          projectId: widget.projectId,
          shotId: shot.id,
          updates: <String, dynamic>{
            'description': descCtrl.text.trim(),
            'dialogue_text': dialogueCtrl.text.trim().isEmpty
                ? null
                : dialogueCtrl.text.trim(),
            'duration_seconds':
                double.tryParse(durCtrl.text.trim()) ?? shot.durationSeconds,
            'camera_movement': movement,
            'transition': transition,
            'effects': <String, bool>{for (final fx in selectedVfx) fx: true},
          },
        ),
      );
    }

    descCtrl.dispose();
    dialogueCtrl.dispose();
    durCtrl.dispose();
  }

  Future<void> _runShotAction(int shotId, Future<void> Function() action) async {
    setState(() {
      _busyIds.add(shotId);
      _error = null;
    });
    try {
      await action();
      await _load();
      widget.onChanged();
    } catch (e) {
      if (mounted) {
        setState(() => _error = e.toString());
      }
    } finally {
      if (mounted) {
        setState(() => _busyIds.remove(shotId));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(top: 10),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: widget.surfaceColor,
        border: Border.all(color: widget.borderColor),
        borderRadius: BorderRadius.circular(4),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          InkWell(
            onTap: () {
              setState(() => _expanded = !_expanded);
              if (_expanded && _shots.isEmpty && !_loading) {
                _load();
              }
            },
            child: Row(
              children: <Widget>[
                Icon(
                  _expanded ? Icons.expand_less : Icons.expand_more,
                  size: 16,
                  color: widget.secondaryColor,
                ),
                const SizedBox(width: 6),
                Text(
                  'SHOTS${_shots.isNotEmpty ? ' (${_shots.length})' : ''}',
                  style: TextStyle(
                    fontSize: 10,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 1.0,
                    color: widget.secondaryColor,
                  ),
                ),
                const Spacer(),
                TextButton.icon(
                  onPressed: () {
                    if (!_expanded) {
                      setState(() => _expanded = true);
                    }
                    _addShotDialog();
                  },
                  icon: const Icon(Icons.add, size: 14),
                  label: const Text('Add Shot'),
                ),
              ],
            ),
          ),
          if (_expanded) ...<Widget>[
            if (_loading)
              const Padding(
                padding: EdgeInsets.all(8),
                child: LinearProgressIndicator(minHeight: 2),
              ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.only(bottom: 6),
                child: Text(
                  _error!,
                  style: TextStyle(fontSize: 11, color: widget.inkColor),
                ),
              ),
            if (!_loading && _shots.isEmpty)
              Text(
                'No shots yet. Rendering uses the scene keyframe directly until shots are added.',
                style: TextStyle(fontSize: 11, color: widget.mutedColor),
              ),
            for (var shotIdx = 0; shotIdx < _shots.length; shotIdx++) ...<Widget>[
              Builder(builder: (_) {
                final shot = _shots[shotIdx];
                return Container(
                margin: const EdgeInsets.only(top: 6),
                padding: const EdgeInsets.all(8),
                decoration: BoxDecoration(
                  color: widget.subtleColor,
                  border: Border.all(color: widget.borderColor),
                  borderRadius: BorderRadius.circular(4),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Wrap(
                      spacing: 8,
                      runSpacing: 4,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: <Widget>[
                        Text(
                          'Shot ${shot.shotNumber}',
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                            fontFamily: 'monospace',
                            color: widget.inkColor,
                          ),
                        ),
                        Text(
                          '${shot.cameraMovement} · ${shot.transition} · ${shot.durationSeconds.toStringAsFixed(1)}s',
                          style: TextStyle(
                            fontSize: 11,
                            fontFamily: 'monospace',
                            color: widget.mutedColor,
                          ),
                        ),
                        if (shot.sfxFilename != null)
                          Text(
                            'SFX: ${shot.sfxFilename}',
                            style: TextStyle(
                              fontSize: 10,
                              color: widget.secondaryColor,
                            ),
                          ),
                        if (shot.keyframeSourceLabel.isNotEmpty)
                          Container(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 4,
                              vertical: 1,
                            ),
                            decoration: BoxDecoration(
                              border: Border.all(color: widget.borderColor),
                              borderRadius: BorderRadius.circular(2),
                            ),
                            child: Text(
                              shot.keyframeSourceLabel,
                              style: TextStyle(
                                fontSize: 9,
                                fontFamily: 'monospace',
                                fontWeight: FontWeight.w700,
                                color: widget.secondaryColor,
                              ),
                            ),
                          ),
                        if (shot.effects.isNotEmpty)
                          Text(
                            'VFX: ${shot.effects.keys.join(', ')}',
                            style: TextStyle(
                              fontSize: 10,
                              fontFamily: 'monospace',
                              color: widget.inkColor,
                            ),
                          ),
                        Text(
                          shot.reviewStatus.toUpperCase(),
                          style: TextStyle(
                            fontSize: 10,
                            fontWeight: FontWeight.w700,
                            fontFamily: 'monospace',
                            color: widget.inkColor,
                          ),
                        ),
                      ],
                    ),
                    if (shot.description.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 4),
                      Text(
                        shot.description,
                        style: TextStyle(fontSize: 12, color: widget.inkColor),
                      ),
                    ],
                    const SizedBox(height: 6),
                    Wrap(
                      spacing: 6,
                      runSpacing: 6,
                      children: <Widget>[
                        OutlinedButton(
                          onPressed: _busyIds.contains(shot.id)
                              ? null
                              : () => _runShotAction(
                                    shot.id,
                                    () => widget.api.generateShotKeyframe(
                                      projectId: widget.projectId,
                                      shotId: shot.id,
                                    ),
                                  ),
                          child: const Text('Mock PNG'),
                        ),
                        OutlinedButton(
                          onPressed: _busyIds.contains(shot.id)
                              ? null
                              : () => _runShotAction(shot.id, () async {
                                    final picked = await FilePicker.pickFile(
                                      type: FileType.custom,
                                      allowedExtensions: const <String>[
                                        'png',
                                        'jpg',
                                        'jpeg',
                                      ],
                                    );
                                    final p = picked?.path;
                                    if (p != null && p.isNotEmpty) {
                                      await widget.api.uploadShotKeyframe(
                                        projectId: widget.projectId,
                                        shotId: shot.id,
                                        filePath: p,
                                      );
                                    }
                                  }),
                          child: const Text('Upload Img'),
                        ),
                        OutlinedButton(
                          onPressed: _busyIds.contains(shot.id)
                              ? null
                              : () => _runShotAction(shot.id, () async {
                                    final picked = await FilePicker.pickFile(
                                      type: FileType.custom,
                                      allowedExtensions: const <String>[
                                        'mp3',
                                        'wav',
                                      ],
                                    );
                                    final p = picked?.path;
                                    if (p != null && p.isNotEmpty) {
                                      await widget.api.uploadShotSfx(
                                        projectId: widget.projectId,
                                        shotId: shot.id,
                                        filePath: p,
                                      );
                                    }
                                  }),
                          child: const Text('Attach SFX'),
                        ),
                        if (shot.sfxPath != null)
                          OutlinedButton.icon(
                            onPressed: () => widget.api.openPreview(
                              projectId: widget.projectId,
                              relativePath: shot.sfxPath!,
                            ),
                            icon: const Icon(Icons.volume_up_outlined, size: 14),
                            label: const Text('Play SFX'),
                          ),
                        OutlinedButton(
                          onPressed: (_busyIds.contains(shot.id) ||
                                  shot.keyframeFilename == null)
                              ? null
                              : () => _runShotAction(
                                    shot.id,
                                    () => widget.api.renderShot(
                                      projectId: widget.projectId,
                                      shotId: shot.id,
                                    ),
                                  ),
                          child: const Text('Render'),
                        ),
                        if (shot.clipPath != null)
                          OutlinedButton.icon(
                            onPressed: () => widget.api.openPreview(
                              projectId: widget.projectId,
                              relativePath: shot.clipPath!,
                            ),
                            icon: const Icon(Icons.play_arrow, size: 14),
                            label: const Text('Preview'),
                          ),
                        IconButton(
                          tooltip: 'Move shot up',
                          onPressed: (shotIdx == 0 || _loading)
                              ? null
                              : () => _moveShot(shotIdx, -1),
                          icon: const Icon(Icons.arrow_upward, size: 15),
                          color: widget.secondaryColor,
                          visualDensity: VisualDensity.compact,
                        ),
                        IconButton(
                          tooltip: 'Move shot down',
                          onPressed: (shotIdx == _shots.length - 1 || _loading)
                              ? null
                              : () => _moveShot(shotIdx, 1),
                          icon: const Icon(Icons.arrow_downward, size: 15),
                          color: widget.secondaryColor,
                          visualDensity: VisualDensity.compact,
                        ),
                        IconButton(
                          tooltip: 'Edit shot & VFX',
                          onPressed: _busyIds.contains(shot.id)
                              ? null
                              : () => _editShotDialog(shot),
                          icon: const Icon(Icons.edit_outlined, size: 16),
                          color: widget.inkColor,
                          visualDensity: VisualDensity.compact,
                        ),
                        IconButton(
                          tooltip: 'Approve shot',
                          onPressed: _busyIds.contains(shot.id)
                              ? null
                              : () => _runShotAction(
                                    shot.id,
                                    () => widget.api.reviewShot(
                                      projectId: widget.projectId,
                                      shotId: shot.id,
                                      status: 'approved',
                                    ),
                                  ),
                          icon: const Icon(Icons.check_circle_outline, size: 16),
                          color: widget.inkColor,
                          visualDensity: VisualDensity.compact,
                        ),
                        IconButton(
                          tooltip: 'Reject shot',
                          onPressed: _busyIds.contains(shot.id)
                              ? null
                              : () => _runShotAction(
                                    shot.id,
                                    () => widget.api.reviewShot(
                                      projectId: widget.projectId,
                                      shotId: shot.id,
                                      status: 'rejected',
                                    ),
                                  ),
                          icon: const Icon(Icons.cancel_outlined, size: 16),
                          color: widget.secondaryColor,
                          visualDensity: VisualDensity.compact,
                        ),
                        IconButton(
                          tooltip: 'Delete shot',
                          onPressed: _busyIds.contains(shot.id)
                              ? null
                              : () async {
                                  final ok = await showConfirmDialog(
                                    context,
                                    title: 'Delete Shot',
                                    message:
                                        'Remove Shot ${shot.shotNumber} and its local media files?',
                                  );
                                  if (!ok || !mounted) {
                                    return;
                                  }
                                  await _runShotAction(
                                    shot.id,
                                    () => widget.api.deleteShot(
                                      projectId: widget.projectId,
                                      shotId: shot.id,
                                    ),
                                  );
                                },
                          icon: const Icon(Icons.delete_outline, size: 16),
                          color: widget.secondaryColor,
                          visualDensity: VisualDensity.compact,
                        ),
                      ],
                    ),
                  ],
                ),
              );
              }),
            ],
          ],
        ],
      ),
    );
  }
}
