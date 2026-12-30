import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import 'confirm_dialog.dart';

class SceneCharactersSection extends StatefulWidget {
  const SceneCharactersSection({
    super.key,
    required this.api,
    required this.projectId,
    required this.sceneId,
    required this.projectCharacters,
    required this.surfaceColor,
    required this.subtleColor,
    required this.borderColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
    this.initiallyExpanded = false,
    this.onChanged,
  });

  final StudioApiClient api;
  final String projectId;
  final int sceneId;
  final List<Character> projectCharacters;
  final Color surfaceColor;
  final Color subtleColor;
  final Color borderColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;
  final bool initiallyExpanded;
  final VoidCallback? onChanged;

  @override
  State<SceneCharactersSection> createState() => _SceneCharactersSectionState();
}

class _SceneCharactersSectionState extends State<SceneCharactersSection> {
  final TextEditingController _overrideCtrl = TextEditingController();
  bool _expanded = false;
  bool _loading = false;
  bool _busy = false;
  String? _error;
  List<SceneCharacterAssignment> _assignments = <SceneCharacterAssignment>[];
  List<CharacterSuggestion> _suggestions = <CharacterSuggestion>[];
  int? _selectedCharId;
  int? _selectedOutfitId;
  List<CharacterOutfit> _charOutfits = <CharacterOutfit>[];
  String _selectedConsistency = 'inherit';

  @override
  void initState() {
    super.initState();
    _expanded = widget.initiallyExpanded;
    if (_expanded) {
      _load();
    }
  }

  @override
  void dispose() {
    _overrideCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final list = await widget.api.listSceneCharacters(
        projectId: widget.projectId,
        sceneId: widget.sceneId,
      );
      if (mounted) {
        setState(() {
          _assignments = list;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = 'Unable to load scene characters: $e';
        });
      }
    }
  }

  Future<void> _loadOutfits(int charId) async {
    try {
      final outfits = await widget.api.listCharacterOutfits(
        projectId: widget.projectId,
        characterId: charId,
      );
      if (mounted && _selectedCharId == charId) {
        setState(() {
          _charOutfits = outfits;
          _selectedOutfitId = null;
        });
      }
    } catch (_) {
      if (mounted && _selectedCharId == charId) {
        setState(() {
          _charOutfits = <CharacterOutfit>[];
          _selectedOutfitId = null;
        });
      }
    }
  }

  Future<void> _assign({
    required int characterId,
    int? outfitId,
    String? consistencyOverride,
    String? appearanceOverride,
  }) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.upsertSceneCharacter(
        projectId: widget.projectId,
        sceneId: widget.sceneId,
        characterId: characterId,
        outfitId: outfitId,
        consistencyOverride:
            consistencyOverride == 'inherit' ? null : consistencyOverride,
        appearanceOverride: (appearanceOverride != null &&
                appearanceOverride.trim().isNotEmpty)
            ? appearanceOverride.trim()
            : null,
      );
      _overrideCtrl.clear();
      await _load();
      if (_suggestions.isNotEmpty) {
        await _suggest();
      }
      widget.onChanged?.call();
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Assign failed: $e');
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _remove(SceneCharacterAssignment item) async {
    final ok = await showConfirmDialog(
      context,
      title: 'Remove Character from Scene',
      message: 'Remove "${item.characterName}" from this scene?',
    );
    if (!ok || !mounted) {
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.deleteSceneCharacter(
        projectId: widget.projectId,
        sceneId: widget.sceneId,
        assignmentId: item.id,
      );
      await _load();
      widget.onChanged?.call();
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Remove failed: $e');
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _suggest() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final list = await widget.api.suggestSceneCharacters(
        projectId: widget.projectId,
        sceneId: widget.sceneId,
      );
      if (mounted) {
        setState(() => _suggestions = list);
      }
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Suggestion failed: $e');
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _previewBundle() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final bundle = await widget.api.getSceneReferenceBundle(
        projectId: widget.projectId,
        sceneId: widget.sceneId,
      );
      if (!mounted) {
        return;
      }
      await showDialog<void>(
        context: context,
        builder: (ctx) => AlertDialog(
          backgroundColor: widget.surfaceColor,
          title: const Text('Reference Bundle Preview'),
          content: SizedBox(
            width: 520,
            child: SingleChildScrollView(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Text(
                    'COMPILED PROMPT',
                    style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w700,
                      color: widget.secondaryColor,
                    ),
                  ),
                  const SizedBox(height: 4),
                  SelectableText(
                    bundle.promptText.isEmpty ? '(empty)' : bundle.promptText,
                    style: TextStyle(fontSize: 12, color: widget.inkColor),
                  ),
                  const SizedBox(height: 12),
                  Text(
                    'ORDERED REFERENCES (${bundle.referenceImages.length})',
                    style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w700,
                      color: widget.secondaryColor,
                    ),
                  ),
                  const SizedBox(height: 4),
                  if (bundle.referenceImages.isEmpty)
                    Text(
                      'No reference images attached.',
                      style: TextStyle(fontSize: 11, color: widget.mutedColor),
                    )
                  else
                    for (final ref in bundle.referenceImages)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 4),
                        child: Text(
                          '• ${ref.characterName} [${ref.category}${ref.isPrimary ? ', primary' : ''}${ref.matchesAssignedOutfit ? ', outfit match' : ''}]: ${ref.filename}',
                          style: TextStyle(
                            fontSize: 11,
                            fontFamily: 'monospace',
                            color: widget.inkColor,
                          ),
                        ),
                      ),
                  if (bundle.warnings.isNotEmpty) ...<Widget>[
                    const SizedBox(height: 10),
                    Text(
                      'WARNINGS',
                      style: TextStyle(
                        fontSize: 10,
                        fontWeight: FontWeight.w700,
                        color: widget.secondaryColor,
                      ),
                    ),
                    for (final w in bundle.warnings)
                      Text(
                        '! $w',
                        style: TextStyle(fontSize: 11, color: widget.inkColor),
                      ),
                  ],
                  if (bundle.note.isNotEmpty) ...<Widget>[
                    const SizedBox(height: 8),
                    Text(
                      bundle.note,
                      style: TextStyle(fontSize: 10, color: widget.mutedColor),
                    ),
                  ],
                ],
              ),
            ),
          ),
          actions: <Widget>[
            FilledButton(
              onPressed: () => Navigator.of(ctx).pop(),
              child: const Text('Close'),
            ),
          ],
        ),
      );
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Bundle preview failed: $e');
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(top: 10),
      decoration: BoxDecoration(
        color: widget.subtleColor,
        border: Border.all(color: widget.borderColor),
        borderRadius: BorderRadius.circular(4),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          InkWell(
            onTap: () {
              final next = !_expanded;
              setState(() => _expanded = next);
              if (next && _assignments.isEmpty) {
                _load();
              }
            },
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
                    'SCENE CHARACTER MEMORY (${_assignments.length})',
                    style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 0.9,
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
                  if (_loading)
                    const LinearProgressIndicator(minHeight: 2)
                  else if (_assignments.isEmpty)
                    Text(
                      'No characters explicitly assigned to this scene.',
                      style: TextStyle(fontSize: 11, color: widget.mutedColor),
                    )
                  else
                    Wrap(
                      spacing: 6,
                      runSpacing: 6,
                      children: <Widget>[
                        for (final a in _assignments)
                          Container(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 8,
                              vertical: 5,
                            ),
                            decoration: BoxDecoration(
                              color: widget.surfaceColor,
                              border: Border.all(color: widget.borderColor),
                              borderRadius: BorderRadius.circular(4),
                            ),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: <Widget>[
                                Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: <Widget>[
                                    Text(
                                      a.characterName,
                                      style: TextStyle(
                                        fontSize: 11,
                                        fontWeight: FontWeight.w600,
                                        color: widget.inkColor,
                                      ),
                                    ),
                                    Text(
                                      '${a.consistencyMode}${a.resolvedOutfitName != null ? ' • ${a.resolvedOutfitName}' : ''} • ${a.referenceCount} ref(s)',
                                      style: TextStyle(
                                        fontSize: 9,
                                        color: widget.mutedColor,
                                      ),
                                    ),
                                    if (a.appearanceOverride != null)
                                      Text(
                                        a.appearanceOverride!,
                                        style: TextStyle(
                                          fontSize: 9,
                                          color: widget.secondaryColor,
                                        ),
                                      ),
                                  ],
                                ),
                                const SizedBox(width: 4),
                                IconButton(
                                  tooltip: 'Remove assignment',
                                  padding: EdgeInsets.zero,
                                  constraints: const BoxConstraints(),
                                  icon: Icon(
                                    Icons.close,
                                    size: 14,
                                    color: widget.secondaryColor,
                                  ),
                                  onPressed: _busy ? null : () => _remove(a),
                                ),
                              ],
                            ),
                          ),
                      ],
                    ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: <Widget>[
                      SizedBox(
                        width: 155,
                        child: DropdownButtonFormField<int?>(
                          initialValue: widget.projectCharacters
                                  .any((c) => c.id == _selectedCharId)
                              ? _selectedCharId
                              : null,
                          isExpanded: true,
                          isDense: true,
                          decoration:
                              const InputDecoration(labelText: 'Character'),
                          items: <DropdownMenuItem<int?>>[
                            for (final c in widget.projectCharacters)
                              DropdownMenuItem<int?>(
                                value: c.id,
                                child: Text(
                                  c.name,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(fontSize: 11),
                                ),
                              ),
                          ],
                          onChanged: _busy
                              ? null
                              : (v) {
                                  setState(() {
                                    _selectedCharId = v;
                                    _selectedOutfitId = null;
                                    _charOutfits = <CharacterOutfit>[];
                                  });
                                  if (v != null) {
                                    _loadOutfits(v);
                                  }
                                },
                        ),
                      ),
                      if (_charOutfits.isNotEmpty)
                        SizedBox(
                          width: 140,
                          child: DropdownButtonFormField<int?>(
                            key: ValueKey<String>(
                              'scene-outfit-${_charOutfits.length}-${_selectedOutfitId ?? 'def'}',
                            ),
                            initialValue: _selectedOutfitId,
                            isExpanded: true,
                            isDense: true,
                            decoration:
                                const InputDecoration(labelText: 'Outfit'),
                            items: <DropdownMenuItem<int?>>[
                              const DropdownMenuItem<int?>(
                                value: null,
                                child: Text('Default outfit',
                                    style: TextStyle(fontSize: 11)),
                              ),
                              for (final o in _charOutfits)
                                DropdownMenuItem<int?>(
                                  value: o.id,
                                  child: Text(
                                    o.name,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(fontSize: 11),
                                  ),
                                ),
                            ],
                            onChanged: _busy
                                ? null
                                : (v) =>
                                    setState(() => _selectedOutfitId = v),
                          ),
                        ),
                      SizedBox(
                        width: 115,
                        child: DropdownButtonFormField<String>(
                          initialValue: _selectedConsistency,
                          isExpanded: true,
                          isDense: true,
                          decoration:
                              const InputDecoration(labelText: 'Consistency'),
                          items: const <String>[
                            'inherit',
                            'locked',
                            'unlocked',
                            'custom',
                          ]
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
                                    setState(() => _selectedConsistency = v);
                                  }
                                },
                        ),
                      ),
                      SizedBox(
                        width: 190,
                        child: TextField(
                          controller: _overrideCtrl,
                          enabled: !_busy,
                          decoration: const InputDecoration(
                            labelText: 'Appearance override',
                            isDense: true,
                          ),
                        ),
                      ),
                      OutlinedButton(
                        onPressed: _busy || _selectedCharId == null
                            ? null
                            : () => _assign(
                                  characterId: _selectedCharId!,
                                  outfitId: _selectedOutfitId,
                                  consistencyOverride: _selectedConsistency,
                                  appearanceOverride: _overrideCtrl.text,
                                ),
                        child: const Text('Assign',
                            style: TextStyle(fontSize: 11)),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    runSpacing: 6,
                    children: <Widget>[
                      OutlinedButton.icon(
                        onPressed: _busy ? null : _suggest,
                        icon: const Icon(Icons.auto_awesome_outlined, size: 14),
                        label: const Text('Suggest from Text',
                            style: TextStyle(fontSize: 11)),
                      ),
                      OutlinedButton.icon(
                        onPressed: _busy ? null : _previewBundle,
                        icon: const Icon(Icons.preview_outlined, size: 14),
                        label: const Text('Preview Reference Bundle',
                            style: TextStyle(fontSize: 11)),
                      ),
                    ],
                  ),
                  if (_suggestions.isNotEmpty) ...<Widget>[
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 6,
                      runSpacing: 6,
                      children: <Widget>[
                        for (final s in _suggestions)
                          ActionChip(
                            label: Text(
                              s.alreadyAssigned
                                  ? '${s.name} (assigned)'
                                  : 'Assign ${s.name} (${s.matchCount}x)',
                              style: const TextStyle(fontSize: 10),
                            ),
                            onPressed: _busy || s.alreadyAssigned
                                ? null
                                : () => _assign(characterId: s.characterId),
                          ),
                      ],
                    ),
                  ],
                  if (_error != null) ...<Widget>[
                    const SizedBox(height: 6),
                    Text(
                      _error!,
                      style: TextStyle(fontSize: 11, color: widget.inkColor),
                    ),
                  ],
                ],
              ),
            ),
        ],
      ),
    );
  }
}
