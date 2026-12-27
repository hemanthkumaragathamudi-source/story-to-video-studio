import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';

class DocumentPanel extends StatefulWidget {
  const DocumentPanel({
    super.key,
    required this.api,
    required this.project,
    required this.geminiKey,
    required this.surfaceColor,
    required this.subtleColor,
    required this.borderColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
    required this.onChanged,
  });

  final StudioApiClient api;
  final StudioProject project;
  final String? geminiKey;
  final Color surfaceColor;
  final Color subtleColor;
  final Color borderColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;
  final VoidCallback onChanged;

  @override
  State<DocumentPanel> createState() => _DocumentPanelState();
}

class _DocumentPanelState extends State<DocumentPanel> {
  List<DocumentPage> _pages = <DocumentPage>[];
  OcrCapabilities? _caps;
  bool _loading = false;
  String? _message;
  String _readingOrder = 'ltr';

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant DocumentPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.project.id != widget.project.id) {
      _load();
    }
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final results = await Future.wait<Object>(<Future<Object>>[
        widget.api.listDocumentPages(widget.project.id),
        widget.api.getOcrCapabilities(),
      ]);
      if (!mounted) {
        return;
      }
      setState(() {
        _pages = results[0] as List<DocumentPage>;
        _caps = results[1] as OcrCapabilities;
        _loading = false;
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _loading = false;
          _message = 'Could not load document pages: $e';
        });
      }
    }
  }

  Future<void> _processFile(String filename) async {
    setState(() => _message = null);
    try {
      await widget.api.processDocument(
        projectId: widget.project.id,
        filename: filename,
      );
      if (mounted) {
        setState(() => _message = 'Queued/processed "$filename".');
      }
      await _load();
      widget.onChanged();
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _message = e.message);
      }
    }
  }

  Future<void> _runOcr(DocumentPage page) async {
    setState(() => _message = null);
    try {
      await widget.api.runPageOcr(
        projectId: widget.project.id,
        pageId: page.id,
        readingOrder: _readingOrder,
        geminiKey: widget.geminiKey,
      );
      await _load();
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _message = e.message);
      }
    }
  }

  Future<void> _editPageText(DocumentPage page) async {
    final ctrl = TextEditingController(text: page.extractedText);
    final saved = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: widget.surfaceColor,
        title: Text('Edit Page ${page.pageNumber} Text'),
        content: SizedBox(
          width: 480,
          child: TextField(
            controller: ctrl,
            maxLines: 8,
            decoration: const InputDecoration(
              labelText: 'OCR / Extracted Text (Speaker: line)',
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
            child: const Text('Save'),
          ),
        ],
      ),
    );
    if (saved == true && mounted) {
      try {
        await widget.api.updateDocumentPage(
          projectId: widget.project.id,
          pageId: page.id,
          extractedText: ctrl.text,
          readingOrder: _readingOrder,
        );
        await _load();
      } on ApiException catch (e) {
        if (mounted) {
          setState(() => _message = e.message);
        }
      }
    }
    ctrl.dispose();
  }

  Future<void> _toScene(DocumentPage page) async {
    try {
      await widget.api.convertPageToScene(
        projectId: widget.project.id,
        pageId: page.id,
      );
      if (mounted) {
        setState(() => _message = 'Added Page ${page.pageNumber} to Storyboard.');
      }
      widget.onChanged();
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _message = e.message);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final caps = _caps;
    final processableUploads = widget.project.uploads
        .where((u) => <String>['pdf', 'docx', 'png', 'jpg', 'jpeg']
            .any((ext) => u.filename.toLowerCase().endsWith('.$ext')))
        .toList();

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: widget.surfaceColor,
        border: Border.all(color: widget.borderColor),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Wrap(
            spacing: 8,
            runSpacing: 6,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Wrap(
                spacing: 8,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: <Widget>[
                  Icon(Icons.menu_book_outlined, size: 16, color: widget.secondaryColor),
                  Text(
                    'DOCUMENTS, PDF & OCR',
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 1.2,
                      color: widget.secondaryColor,
                    ),
                  ),
                  if (caps != null)
                    Text(
                      'PDF: ${caps.pdfTextAvailable ? 'pypdf' : 'off'}'
                      ' · Render: ${caps.pdfRenderAvailable ? 'pdfium' : 'opt'}'
                      ' · Local OCR: ${caps.localOcrAvailable ? caps.engine : 'manual/BYOK'}',
                      style: TextStyle(
                        fontSize: 10,
                        fontFamily: 'monospace',
                        color: widget.mutedColor,
                      ),
                    ),
                ],
              ),
              Wrap(
                spacing: 6,
                children: <Widget>[
                  ChoiceChip(
                    label: const Text('LTR (Manhwa)'),
                    selected: _readingOrder == 'ltr',
                    onSelected: (_) => setState(() => _readingOrder = 'ltr'),
                  ),
                  ChoiceChip(
                    label: const Text('RTL (Manga)'),
                    selected: _readingOrder == 'rtl_vertical',
                    onSelected: (_) => setState(() => _readingOrder = 'rtl_vertical'),
                  ),
                  IconButton(
                    tooltip: 'Refresh pages',
                    onPressed: _load,
                    icon: const Icon(Icons.refresh, size: 16),
                    color: widget.secondaryColor,
                    visualDensity: VisualDensity.compact,
                  ),
                ],
              ),
            ],
          ),
          if (processableUploads.isNotEmpty) ...<Widget>[
            const SizedBox(height: 8),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: processableUploads.take(5).map((u) {
                return OutlinedButton.icon(
                  onPressed: () => _processFile(u.filename),
                  icon: const Icon(Icons.document_scanner_outlined, size: 14),
                  label: Text('Process ${u.filename}'),
                );
              }).toList(),
            ),
          ],
          if (_loading)
            const Padding(
              padding: EdgeInsets.only(top: 8),
              child: LinearProgressIndicator(minHeight: 2),
            ),
          if (_message != null) ...<Widget>[
            const SizedBox(height: 6),
            Text(_message!, style: TextStyle(fontSize: 11, color: widget.inkColor)),
          ],
          if (_pages.isEmpty && !_loading) ...<Widget>[
            const SizedBox(height: 6),
            Text(
              'No extracted pages yet. Upload a PDF, DOCX, or comic page and click Process.',
              style: TextStyle(fontSize: 12, color: widget.mutedColor),
            ),
          ],
          for (final page in _pages.take(8)) ...<Widget>[
            Container(
              margin: const EdgeInsets.only(top: 8),
              padding: const EdgeInsets.all(10),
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
                        '${page.sourceFilename} · p.${page.pageNumber} (${page.pageType})',
                        style: TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w700,
                          fontFamily: 'monospace',
                          color: widget.inkColor,
                        ),
                      ),
                      if (page.ocrProvider != null)
                        Text(
                          'OCR: ${page.ocrProvider}',
                          style: TextStyle(fontSize: 10, color: widget.mutedColor),
                        ),
                    ],
                  ),
                  if (page.extractedText.isNotEmpty) ...<Widget>[
                    const SizedBox(height: 4),
                    Text(
                      page.extractedText,
                      maxLines: 3,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 12, color: widget.secondaryColor),
                    ),
                  ],
                  const SizedBox(height: 6),
                  Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    children: <Widget>[
                      if (page.imagePath != null)
                        OutlinedButton(
                          onPressed: () => _runOcr(page),
                          child: const Text('Run OCR'),
                        ),
                      OutlinedButton(
                        onPressed: () => _editPageText(page),
                        child: const Text('Edit Text'),
                      ),
                      FilledButton(
                        onPressed: () => _toScene(page),
                        child: const Text('To Scene'),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}
