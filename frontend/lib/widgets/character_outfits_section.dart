import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import 'confirm_dialog.dart';

class CharacterOutfitsSection extends StatefulWidget {
  const CharacterOutfitsSection({
    super.key,
    required this.api,
    required this.projectId,
    required this.characterId,
    required this.surfaceColor,
    required this.borderColor,
    required this.subtleColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
    this.onOutfitsChanged,
  });

  final StudioApiClient api;
  final String projectId;
  final int characterId;
  final Color surfaceColor;
  final Color borderColor;
  final Color subtleColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;
  final ValueChanged<List<CharacterOutfit>>? onOutfitsChanged;

  @override
  State<CharacterOutfitsSection> createState() =>
      _CharacterOutfitsSectionState();
}

class _CharacterOutfitsSectionState extends State<CharacterOutfitsSection> {
  final TextEditingController _nameCtrl = TextEditingController();
  final TextEditingController _descCtrl = TextEditingController();
  List<CharacterOutfit> _outfits = <CharacterOutfit>[];
  bool _loading = true;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    _descCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final list = await widget.api.listCharacterOutfits(
        projectId: widget.projectId,
        characterId: widget.characterId,
      );
      if (mounted) {
        setState(() {
          _outfits = list;
          _loading = false;
          _error = null;
        });
        widget.onOutfitsChanged?.call(list);
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = 'Unable to load outfits: $e';
        });
      }
    }
  }

  Future<void> _add() async {
    final name = _nameCtrl.text.trim();
    if (_busy || name.isEmpty) {
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.addCharacterOutfit(
        projectId: widget.projectId,
        characterId: widget.characterId,
        name: name,
        description: _descCtrl.text.trim(),
        isDefault: _outfits.isEmpty,
      );
      _nameCtrl.clear();
      _descCtrl.clear();
      await _load();
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Add outfit failed: $e');
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _setDefault(CharacterOutfit outfit) async {
    if (_busy || outfit.isDefault) {
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.updateCharacterOutfit(
        projectId: widget.projectId,
        characterId: widget.characterId,
        outfitId: outfit.id,
        updates: const <String, dynamic>{'is_default': true},
      );
      await _load();
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Failed setting default outfit: $e');
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _edit(CharacterOutfit outfit) async {
    final nameEdit = TextEditingController(text: outfit.name);
    final descEdit = TextEditingController(text: outfit.description ?? '');
    bool isDefault = outfit.isDefault;
    final saved = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDlg) => AlertDialog(
          backgroundColor: widget.surfaceColor,
          title: Text('Edit Outfit — ${outfit.name}'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              TextField(
                controller: nameEdit,
                decoration: const InputDecoration(labelText: 'Outfit name'),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: descEdit,
                minLines: 1,
                maxLines: 3,
                decoration:
                    const InputDecoration(labelText: 'Outfit description'),
              ),
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Default outfit',
                    style: TextStyle(fontSize: 12)),
                value: isDefault,
                onChanged: (v) => setDlg(() => isDefault = v ?? false),
              ),
            ],
          ),
          actions: <Widget>[
            OutlinedButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.of(ctx).pop(true),
              child: const Text('Save'),
            ),
          ],
        ),
      ),
    );
    if (saved == true && mounted) {
      final newName = nameEdit.text.trim();
      if (newName.isNotEmpty) {
        setState(() {
          _busy = true;
          _error = null;
        });
        try {
          await widget.api.updateCharacterOutfit(
            projectId: widget.projectId,
            characterId: widget.characterId,
            outfitId: outfit.id,
            updates: <String, dynamic>{
              'name': newName,
              'description': descEdit.text.trim().isEmpty
                  ? null
                  : descEdit.text.trim(),
              'is_default': isDefault,
            },
          );
          await _load();
        } catch (e) {
          if (mounted) {
            setState(() => _error = 'Update failed: $e');
          }
        } finally {
          if (mounted) {
            setState(() => _busy = false);
          }
        }
      }
    }
    nameEdit.dispose();
    descEdit.dispose();
  }

  Future<void> _delete(CharacterOutfit outfit) async {
    final ok = await showConfirmDialog(
      context,
      title: 'Delete Outfit',
      message:
          'Delete "${outfit.name}"? Linked reference images will be kept as general references.',
    );
    if (!ok || !mounted) {
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.api.deleteCharacterOutfit(
        projectId: widget.projectId,
        characterId: widget.characterId,
        outfitId: outfit.id,
      );
      await _load();
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Delete failed: $e');
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          'OUTFITS (${_outfits.length})',
          style: TextStyle(
            fontSize: 10,
            fontWeight: FontWeight.w700,
            letterSpacing: 0.9,
            color: widget.secondaryColor,
          ),
        ),
        const SizedBox(height: 6),
        if (_loading)
          const LinearProgressIndicator(minHeight: 2)
        else if (_outfits.isEmpty)
          Text(
            'No saved outfits yet (uses default outfit field).',
            style: TextStyle(fontSize: 11, color: widget.mutedColor),
          )
        else
          Column(
            children: <Widget>[
              for (final o in _outfits)
                Container(
                  margin: const EdgeInsets.only(bottom: 6),
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 6,
                  ),
                  decoration: BoxDecoration(
                    color: widget.subtleColor,
                    border: Border.all(
                      color: o.isDefault ? widget.inkColor : widget.borderColor,
                    ),
                    borderRadius: BorderRadius.circular(4),
                  ),
                  child: Row(
                    children: <Widget>[
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Row(
                              children: <Widget>[
                                Text(
                                  o.name,
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w600,
                                    color: widget.inkColor,
                                  ),
                                ),
                                if (o.isDefault) ...<Widget>[
                                  const SizedBox(width: 6),
                                  Container(
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 4,
                                      vertical: 1,
                                    ),
                                    decoration: BoxDecoration(
                                      border:
                                          Border.all(color: widget.inkColor),
                                      borderRadius: BorderRadius.circular(2),
                                    ),
                                    child: Text(
                                      'DEFAULT',
                                      style: TextStyle(
                                        fontSize: 8,
                                        fontWeight: FontWeight.w700,
                                        color: widget.inkColor,
                                      ),
                                    ),
                                  ),
                                ],
                              ],
                            ),
                            if (o.description != null &&
                                o.description!.isNotEmpty)
                              Text(
                                o.description!,
                                style: TextStyle(
                                  fontSize: 10,
                                  color: widget.mutedColor,
                                ),
                              ),
                          ],
                        ),
                      ),
                      IconButton(
                        tooltip:
                            o.isDefault ? 'Default outfit' : 'Set as default',
                        visualDensity: VisualDensity.compact,
                        onPressed:
                            _busy || o.isDefault ? null : () => _setDefault(o),
                        icon: Icon(
                          o.isDefault
                              ? Icons.star_rounded
                              : Icons.star_outline_rounded,
                          size: 16,
                          color: widget.inkColor,
                        ),
                      ),
                      IconButton(
                        tooltip: 'Edit outfit',
                        visualDensity: VisualDensity.compact,
                        onPressed: _busy ? null : () => _edit(o),
                        icon: Icon(
                          Icons.edit_outlined,
                          size: 15,
                          color: widget.secondaryColor,
                        ),
                      ),
                      IconButton(
                        tooltip: 'Delete outfit',
                        visualDensity: VisualDensity.compact,
                        onPressed: _busy ? null : () => _delete(o),
                        icon: Icon(
                          Icons.close,
                          size: 15,
                          color: widget.secondaryColor,
                        ),
                      ),
                    ],
                  ),
                ),
            ],
          ),
        const SizedBox(height: 6),
        Row(
          children: <Widget>[
            Expanded(
              flex: 2,
              child: TextField(
                controller: _nameCtrl,
                enabled: !_busy,
                decoration: const InputDecoration(
                  labelText: 'New outfit name',
                  hintText: 'e.g. Battle Armor',
                  isDense: true,
                ),
              ),
            ),
            const SizedBox(width: 6),
            Expanded(
              flex: 3,
              child: TextField(
                controller: _descCtrl,
                enabled: !_busy,
                decoration: const InputDecoration(
                  labelText: 'Description',
                  hintText: 'e.g. Black cloak, silver clasp',
                  isDense: true,
                ),
              ),
            ),
            const SizedBox(width: 6),
            OutlinedButton(
              onPressed: _busy ? null : _add,
              child: const Text('Add Outfit', style: TextStyle(fontSize: 11)),
            ),
          ],
        ),
        if (_error != null) ...<Widget>[
          const SizedBox(height: 4),
          Text(
            _error!,
            style: TextStyle(fontSize: 11, color: widget.inkColor),
          ),
        ],
      ],
    );
  }
}
