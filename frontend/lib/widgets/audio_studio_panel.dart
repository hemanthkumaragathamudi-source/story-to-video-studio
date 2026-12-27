import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api_client.dart';
import '../models.dart';
import 'confirm_dialog.dart';

class AudioStudioPanel extends StatefulWidget {
  const AudioStudioPanel({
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
  State<AudioStudioPanel> createState() => _AudioStudioPanelState();
}

class _AudioStudioPanelState extends State<AudioStudioPanel> {
  bool _expanded = false;
  bool _busy = false;
  String? _status;
  String? _error;

  late double _volume;
  late double _duckAmount;
  late bool _loop;
  late bool _duckingEnabled;
  late TextEditingController _startCtrl;
  late TextEditingController _endCtrl;
  late TextEditingController _fadeInCtrl;
  late TextEditingController _fadeOutCtrl;

  List<SfxEvent> _sfxEvents = <SfxEvent>[];
  List<AudioLicenseRecord> _licenses = <AudioLicenseRecord>[];

  @override
  void initState() {
    super.initState();
    _syncControllersFromProject();
  }

  void _syncControllersFromProject() {
    final p = widget.project;
    _volume = p.musicVolume.clamp(0.0, 1.0);
    _duckAmount = p.musicDuckAmount.clamp(0.1, 0.95);
    _loop = p.musicLoop;
    _duckingEnabled = p.musicDuckingEnabled;
    _startCtrl = TextEditingController(text: p.musicStartSec.toStringAsFixed(1));
    _endCtrl = TextEditingController(
      text: p.musicEndSec != null ? p.musicEndSec!.toStringAsFixed(1) : '',
    );
    _fadeInCtrl =
        TextEditingController(text: p.musicFadeInSec.toStringAsFixed(1));
    _fadeOutCtrl =
        TextEditingController(text: p.musicFadeOutSec.toStringAsFixed(1));
  }

  @override
  void didUpdateWidget(covariant AudioStudioPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.project.id != widget.project.id) {
      _startCtrl.dispose();
      _endCtrl.dispose();
      _fadeInCtrl.dispose();
      _fadeOutCtrl.dispose();
      _syncControllersFromProject();
      _sfxEvents = <SfxEvent>[];
      _licenses = <AudioLicenseRecord>[];
      _status = null;
      _error = null;
      if (_expanded) {
        _loadLists();
      }
    }
  }

  @override
  void dispose() {
    _startCtrl.dispose();
    _endCtrl.dispose();
    _fadeInCtrl.dispose();
    _fadeOutCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadLists() async {
    try {
      final results = await Future.wait<dynamic>(<Future<dynamic>>[
        widget.api.listSfxEvents(projectId: widget.project.id),
        widget.api.listAudioLicenses(widget.project.id),
      ]);
      if (!mounted) {
        return;
      }
      setState(() {
        _sfxEvents = results[0] as List<SfxEvent>;
        _licenses = results[1] as List<AudioLicenseRecord>;
        _error = null;
      });
    } catch (e) {
      if (mounted) {
        setState(() => _error = e.toString());
      }
    }
  }

  bool get _hasUnsavedMusicChanges {
    final p = widget.project;
    final start = double.tryParse(_startCtrl.text.trim()) ?? 0.0;
    final endRaw = _endCtrl.text.trim();
    final end = endRaw.isEmpty ? null : double.tryParse(endRaw);
    final fi = double.tryParse(_fadeInCtrl.text.trim()) ?? 0.5;
    final fo = double.tryParse(_fadeOutCtrl.text.trim()) ?? 1.5;
    return (_volume - p.musicVolume).abs() > 0.005 ||
        (_duckAmount - p.musicDuckAmount).abs() > 0.005 ||
        _loop != p.musicLoop ||
        _duckingEnabled != p.musicDuckingEnabled ||
        (start - p.musicStartSec).abs() > 0.01 ||
        end != p.musicEndSec ||
        (fi - p.musicFadeInSec).abs() > 0.01 ||
        (fo - p.musicFadeOutSec).abs() > 0.01;
  }

  Future<void> _saveMusicSettings() async {
    setState(() {
      _busy = true;
      _error = null;
      _status = null;
    });
    try {
      final endRaw = _endCtrl.text.trim();
      final updated = await widget.api.updateMusicSettings(
        projectId: widget.project.id,
        settings: <String, dynamic>{
          'music_volume': _volume,
          'music_start_sec': double.tryParse(_startCtrl.text.trim()) ?? 0.0,
          'music_end_sec': endRaw.isEmpty ? null : double.tryParse(endRaw),
          'music_fade_in_sec': double.tryParse(_fadeInCtrl.text.trim()) ?? 0.5,
          'music_fade_out_sec':
              double.tryParse(_fadeOutCtrl.text.trim()) ?? 1.5,
          'music_loop': _loop,
          'music_ducking_enabled': _duckingEnabled,
          'music_duck_amount': _duckAmount,
        },
      );
      widget.onProjectUpdated(updated);
      if (mounted) {
        setState(() => _status = 'Music & ducking settings saved.');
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

  Future<void> _addSfxDialog() async {
    if (widget.project.scenes.isEmpty) {
      setState(() => _error = 'Add a scene before attaching timeline SFX.');
      return;
    }
    final picked = await FilePicker.pickFile(
      type: FileType.custom,
      allowedExtensions: const <String>['mp3', 'wav'],
    );
    final filePath = picked?.path;
    if (filePath == null || filePath.isEmpty || !mounted) {
      return;
    }

    int sceneNum = widget.project.scenes.first.sceneNumber;
    String category = 'custom';
    final labelCtrl = TextEditingController();
    final startCtrl = TextEditingController(text: '0.0');
    final volCtrl = TextEditingController(text: '0.6');
    final fadeInCtrl = TextEditingController(text: '0.0');
    final fadeOutCtrl = TextEditingController(text: '0.0');

    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialog) => AlertDialog(
          backgroundColor: widget.surfaceColor,
          title: const Text('Add Timed SFX Event'),
          content: SizedBox(
            width: 420,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  DropdownButtonFormField<int>(
                    initialValue: sceneNum,
                    decoration: const InputDecoration(labelText: 'Scene'),
                    items: widget.project.scenes
                        .map(
                          (s) => DropdownMenuItem<int>(
                            value: s.sceneNumber,
                            child: Text('Scene ${s.sceneNumber}: ${s.title}'),
                          ),
                        )
                        .toList(),
                    onChanged: (v) {
                      if (v != null) {
                        setDialog(() => sceneNum = v);
                      }
                    },
                  ),
                  const SizedBox(height: 8),
                  DropdownButtonFormField<String>(
                    initialValue: category,
                    decoration: const InputDecoration(labelText: 'Category'),
                    items: kSfxCategories
                        .map(
                          (c) => DropdownMenuItem<String>(
                            value: c,
                            child: Text(c),
                          ),
                        )
                        .toList(),
                    onChanged: (v) {
                      if (v != null) {
                        setDialog(() => category = v);
                      }
                    },
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: labelCtrl,
                    decoration:
                        const InputDecoration(labelText: 'Label (optional)'),
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: TextField(
                          controller: startCtrl,
                          keyboardType: TextInputType.number,
                          decoration:
                              const InputDecoration(labelText: 'Start (sec)'),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: TextField(
                          controller: volCtrl,
                          keyboardType: TextInputType.number,
                          decoration:
                              const InputDecoration(labelText: 'Volume (0-1.5)'),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: TextField(
                          controller: fadeInCtrl,
                          keyboardType: TextInputType.number,
                          decoration:
                              const InputDecoration(labelText: 'Fade in (s)'),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: TextField(
                          controller: fadeOutCtrl,
                          keyboardType: TextInputType.number,
                          decoration:
                              const InputDecoration(labelText: 'Fade out (s)'),
                        ),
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
              child: const Text('Upload SFX'),
            ),
          ],
        ),
      ),
    );

    if (ok == true && mounted) {
      setState(() {
        _busy = true;
        _error = null;
      });
      try {
        await widget.api.uploadSfxEvent(
          projectId: widget.project.id,
          filePath: filePath,
          sceneNumber: sceneNum,
          category: category,
          label: labelCtrl.text.trim(),
          startSeconds: double.tryParse(startCtrl.text.trim()) ?? 0.0,
          volume: double.tryParse(volCtrl.text.trim()) ?? 0.6,
          fadeInSec: double.tryParse(fadeInCtrl.text.trim()) ?? 0.0,
          fadeOutSec: double.tryParse(fadeOutCtrl.text.trim()) ?? 0.0,
        );
        await _loadLists();
        if (mounted) {
          setState(() => _status = 'SFX added to Scene $sceneNum.');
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

    labelCtrl.dispose();
    startCtrl.dispose();
    volCtrl.dispose();
    fadeInCtrl.dispose();
    fadeOutCtrl.dispose();
  }

  Future<void> _addLicenseDialog() async {
    String role = 'music';
    final fileCtrl = TextEditingController(
      text: widget.project.musicFilename ?? '',
    );
    final sourceCtrl = TextEditingController();
    final creatorCtrl = TextEditingController();
    final licenseCtrl = TextEditingController(text: 'CC-BY-4.0');
    final restrictCtrl = TextEditingController();
    final attrCtrl = TextEditingController();

    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialog) => AlertDialog(
          backgroundColor: widget.surfaceColor,
          title: const Text('Record Audio License'),
          content: SizedBox(
            width: 440,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  DropdownButtonFormField<String>(
                    initialValue: role,
                    decoration: const InputDecoration(labelText: 'Media role'),
                    items: const <String>['music', 'sfx', 'voice', 'other']
                        .map(
                          (r) => DropdownMenuItem<String>(
                            value: r,
                            child: Text(r.toUpperCase()),
                          ),
                        )
                        .toList(),
                    onChanged: (v) {
                      if (v != null) {
                        setDialog(() => role = v);
                      }
                    },
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: fileCtrl,
                    decoration: const InputDecoration(labelText: 'Filename'),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: sourceCtrl,
                    decoration:
                        const InputDecoration(labelText: 'Source / URL'),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: creatorCtrl,
                    decoration: const InputDecoration(labelText: 'Creator'),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: licenseCtrl,
                    decoration: const InputDecoration(
                      labelText: 'License (e.g. CC0, CC-BY-4.0, Commercial)',
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: restrictCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Usage restrictions (optional)',
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: attrCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Attribution text (optional)',
                    ),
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
              child: const Text('Save Record'),
            ),
          ],
        ),
      ),
    );

    if (ok == true && mounted) {
      try {
        await widget.api.addAudioLicense(
          projectId: widget.project.id,
          mediaRole: role,
          originalFilename: fileCtrl.text.trim(),
          source: sourceCtrl.text.trim(),
          creator: creatorCtrl.text.trim(),
          licenseType: licenseCtrl.text.trim().isEmpty
              ? 'unknown'
              : licenseCtrl.text.trim(),
          usageRestrictions: restrictCtrl.text.trim(),
          attributionText: attrCtrl.text.trim(),
        );
        await _loadLists();
        if (mounted) {
          setState(() => _status = 'Audio license record saved.');
        }
      } catch (e) {
        if (mounted) {
          setState(() => _error = e.toString());
        }
      }
    }

    fileCtrl.dispose();
    sourceCtrl.dispose();
    creatorCtrl.dispose();
    licenseCtrl.dispose();
    restrictCtrl.dispose();
    attrCtrl.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final musicFile = widget.project.musicFilename;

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
                _loadLists();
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
                  'AUDIO STUDIO — MUSIC, DUCKING, SFX & CREDITS',
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 1.0,
                    color: widget.secondaryColor,
                  ),
                ),
                const Spacer(),
                Text(
                  musicFile != null ? 'Music: $musicFile' : 'No music',
                  style: TextStyle(
                    fontSize: 10,
                    fontFamily: 'monospace',
                    color: widget.mutedColor,
                  ),
                ),
                if (_hasUnsavedMusicChanges)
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
              ],
            ),
          ),
          if (_expanded) ...<Widget>[
            const SizedBox(height: 12),
            Text(
              'BACKGROUND MUSIC & DUCKING',
              style: TextStyle(
                fontSize: 10,
                fontWeight: FontWeight.w700,
                letterSpacing: 0.9,
                color: widget.secondaryColor,
              ),
            ),
            const SizedBox(height: 6),
            Wrap(
              spacing: 10,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                SizedBox(
                  width: 220,
                  child: Row(
                    children: <Widget>[
                      Text(
                        'Vol ${(100 * _volume).round()}%',
                        style: TextStyle(
                          fontSize: 11,
                          fontFamily: 'monospace',
                          color: widget.inkColor,
                        ),
                      ),
                      Expanded(
                        child: Slider(
                          value: _volume,
                          onChanged: (v) => setState(() => _volume = v),
                        ),
                      ),
                    ],
                  ),
                ),
                SizedBox(
                  width: 90,
                  child: TextField(
                    controller: _startCtrl,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(
                      labelText: 'Start (s)',
                      isDense: true,
                    ),
                  ),
                ),
                SizedBox(
                  width: 90,
                  child: TextField(
                    controller: _endCtrl,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(
                      labelText: 'End (s)',
                      isDense: true,
                    ),
                  ),
                ),
                SizedBox(
                  width: 95,
                  child: TextField(
                    controller: _fadeInCtrl,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(
                      labelText: 'Fade In',
                      isDense: true,
                    ),
                  ),
                ),
                SizedBox(
                  width: 95,
                  child: TextField(
                    controller: _fadeOutCtrl,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(
                      labelText: 'Fade Out',
                      isDense: true,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Wrap(
              spacing: 12,
              runSpacing: 6,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                FilterChip(
                  label: const Text('Loop Music', style: TextStyle(fontSize: 11)),
                  selected: _loop,
                  onSelected: (v) => setState(() => _loop = v),
                  selectedColor: widget.inkColor,
                  labelStyle: TextStyle(
                    color: _loop ? widget.surfaceColor : widget.inkColor,
                  ),
                  backgroundColor: widget.subtleColor,
                  side: BorderSide(color: widget.borderColor),
                  visualDensity: VisualDensity.compact,
                ),
                FilterChip(
                  label: const Text(
                    'Auto-Duck Under Dialogue',
                    style: TextStyle(fontSize: 11),
                  ),
                  selected: _duckingEnabled,
                  onSelected: (v) => setState(() => _duckingEnabled = v),
                  selectedColor: widget.inkColor,
                  labelStyle: TextStyle(
                    color:
                        _duckingEnabled ? widget.surfaceColor : widget.inkColor,
                  ),
                  backgroundColor: widget.subtleColor,
                  side: BorderSide(color: widget.borderColor),
                  visualDensity: VisualDensity.compact,
                ),
                if (_duckingEnabled)
                  SizedBox(
                    width: 210,
                    child: Row(
                      children: <Widget>[
                        Text(
                          'Duck ${(100 * _duckAmount).round()}%',
                          style: TextStyle(
                            fontSize: 10,
                            fontFamily: 'monospace',
                            color: widget.secondaryColor,
                          ),
                        ),
                        Expanded(
                          child: Slider(
                            value: _duckAmount,
                            min: 0.1,
                            max: 0.95,
                            onChanged: (v) => setState(() => _duckAmount = v),
                          ),
                        ),
                      ],
                    ),
                  ),
                FilledButton(
                  onPressed: _busy ? null : _saveMusicSettings,
                  child: const Text('Save Audio Settings'),
                ),
                if (musicFile != null)
                  OutlinedButton.icon(
                    onPressed: widget.project.musicPath == null
                        ? null
                        : () => widget.api.openPreview(
                              projectId: widget.project.id,
                              relativePath: widget.project.musicPath!,
                            ),
                    icon: const Icon(Icons.play_arrow, size: 14),
                    label: const Text('Preview Music'),
                  ),
              ],
            ),
            const Divider(height: 24),
            Row(
              children: <Widget>[
                Text(
                  'TIMED SFX (${_sfxEvents.length})',
                  style: TextStyle(
                    fontSize: 10,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 0.9,
                    color: widget.secondaryColor,
                  ),
                ),
                const Spacer(),
                OutlinedButton.icon(
                  onPressed: _busy ? null : _addSfxDialog,
                  icon: const Icon(Icons.add, size: 14),
                  label: const Text('Add SFX'),
                ),
              ],
            ),
            const SizedBox(height: 6),
            if (_sfxEvents.isEmpty)
              Text(
                'No timed scene SFX yet. Upload rain, wind, footsteps, impact, or door sounds.',
                style: TextStyle(fontSize: 11, color: widget.mutedColor),
              )
            else
              for (final ev in _sfxEvents)
                Container(
                  margin: const EdgeInsets.only(top: 6),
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
                          'S${ev.sceneNumber} · [${ev.category.toUpperCase()}] '
                          '${ev.label ?? ev.originalFilename ?? ev.filename} '
                          '@ ${ev.startSeconds.toStringAsFixed(1)}s · '
                          'vol ${(100 * ev.volume).round()}%',
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 11,
                            fontFamily: 'monospace',
                            color: widget.inkColor,
                          ),
                        ),
                      ),
                      IconButton(
                        tooltip: 'Preview SFX',
                        onPressed: () => widget.api.openPreview(
                          projectId: widget.project.id,
                          relativePath: ev.filePath,
                        ),
                        icon: const Icon(Icons.play_arrow, size: 16),
                        color: widget.inkColor,
                        visualDensity: VisualDensity.compact,
                      ),
                      IconButton(
                        tooltip: 'Delete SFX',
                        onPressed: () async {
                          final ok = await showConfirmDialog(
                            context,
                            title: 'Delete SFX Event',
                            message:
                                'Remove "${ev.label ?? ev.originalFilename ?? ev.filename}" from Scene ${ev.sceneNumber}?',
                          );
                          if (!ok || !mounted) {
                            return;
                          }
                          await widget.api.deleteSfxEvent(
                            projectId: widget.project.id,
                            sfxId: ev.id,
                          );
                          await _loadLists();
                        },
                        icon: const Icon(Icons.delete_outline, size: 16),
                        color: widget.secondaryColor,
                        visualDensity: VisualDensity.compact,
                      ),
                    ],
                  ),
                ),
            const Divider(height: 24),
            Row(
              children: <Widget>[
                Text(
                  'AUDIO LICENSING & CREDITS (${_licenses.length})',
                  style: TextStyle(
                    fontSize: 10,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 0.9,
                    color: widget.secondaryColor,
                  ),
                ),
                const Spacer(),
                OutlinedButton.icon(
                  onPressed: () async {
                    final url = widget.api.exportCreditsUrl(widget.project.id);
                    await Clipboard.setData(ClipboardData(text: url));
                    if (mounted) {
                      setState(() => _status = 'Copied credits.txt URL.');
                    }
                  },
                  icon: const Icon(Icons.copy, size: 14),
                  label: const Text('Credits URL'),
                ),
                const SizedBox(width: 6),
                OutlinedButton.icon(
                  onPressed: _addLicenseDialog,
                  icon: const Icon(Icons.verified_user_outlined, size: 14),
                  label: const Text('Add License'),
                ),
              ],
            ),
            const SizedBox(height: 4),
            Text(
              'User-supplied records only; exported to credits.txt alongside final.mp4. No copyrighted audio is bundled.',
              style: TextStyle(fontSize: 10, color: widget.mutedColor),
            ),
            for (final lic in _licenses)
              Container(
                margin: const EdgeInsets.only(top: 6),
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
                        '[${lic.mediaRole.toUpperCase()}] '
                        '${lic.originalFilename ?? lic.filePath ?? '(asset)'} — '
                        '${lic.licenseType}'
                        '${lic.creator != null ? ' · by ${lic.creator}' : ''}',
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: 11,
                          color: widget.inkColor,
                        ),
                      ),
                    ),
                    IconButton(
                      tooltip: 'Delete license record',
                      onPressed: () async {
                        final ok = await showConfirmDialog(
                          context,
                          title: 'Delete License Record',
                          message:
                              'Remove license record for "${lic.originalFilename ?? lic.filePath ?? '(asset)'}"?',
                        );
                        if (!ok || !mounted) {
                          return;
                        }
                        await widget.api.deleteAudioLicense(
                          projectId: widget.project.id,
                          licenseId: lic.id,
                        );
                        await _loadLists();
                      },
                      icon: const Icon(Icons.delete_outline, size: 16),
                      color: widget.secondaryColor,
                      visualDensity: VisualDensity.compact,
                    ),
                  ],
                ),
              ),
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
