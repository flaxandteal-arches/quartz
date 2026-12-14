import ko from "knockout";
import koMapping from "knockout-mapping";
import _ from "underscore";
import arches from "arches";
import Dropzone from "dropzone";
import uuid from "uuid";
import CardComponentViewModel from "viewmodels/card-component";
import WorkbenchComponentViewModel from "views/components/workbench";
import PhotoGallery from "viewmodels/photo-gallery";
import imageMetadata from "utils/image-metadata";
import photoGalleryCardTemplate from "templates/views/components/cards/photo-gallery-card.htm";
import AlertViewModel from "viewmodels/alert";
import "bindings/slide";
import "bindings/fadeVisible";
import "bindings/dropzone";
import "bindings/gallery";


ko.bindingHandlers.scrollIntoViewWhen = {
    update: function(element, valueAccessor, allBindings, viewModel, bindingContext) {
        if (!ko.unwrap(valueAccessor())) {
            return;
        }
        var container = element.closest('.gallery-thumbnails, .photo-workbench-photos');
        var vertical = container.classList.contains('photo-workbench-photos');
        var nudgeOnly = vertical ?
            bindingContext.$parent.selectingFromList :
            bindingContext.$parent.selectingFromBar;
        // Selection passes through "nothing selected", which hides the bar via displayContent,
        // so measure once the update has finished.
        setTimeout(function() {
            var containerRect = container.getBoundingClientRect();
            var rect = element.getBoundingClientRect();
            var start = vertical ? containerRect.top : containerRect.left;
            var end = vertical ? containerRect.bottom : containerRect.right;
            // core sizes the bar as 100% - 400px, so its end can sit under a wider side panel
            var panel = document.querySelector('.workbench-card-sidepanel');
            if (!vertical && panel && panel.offsetWidth) {
                var panelLeft = panel.getBoundingClientRect().left;
                if (panelLeft > start && panelLeft < end) {
                    end = panelLeft;
                }
            }
            var elStart = vertical ? rect.top : rect.left;
            var elEnd = vertical ? rect.bottom : rect.right;
            var size = vertical ? rect.height : rect.width;
            var delta = 0;
            if (!nudgeOnly) {
                delta = elStart - start - (end - start - size) / 2;
            } else if (elStart < start) {
                delta = elStart - start;
            } else if (elEnd > end) {
                delta = elEnd - end;
            }
            if (vertical) {
                container.scrollTop += delta;
            } else {
                container.scrollLeft += delta;
            }
        }, 0);
    }
};

const viewModel = function(params) {

    params.configKeys = ['acceptedFiles', 'maxFilesize'];
    var self = this;
    CardComponentViewModel.apply(this, [params]);
    WorkbenchComponentViewModel.apply(this, [params]);
    if (this.card && this.card.activeTab) {
        self.activeTab(this.card.activeTab);
    }

    this.photoGallery = new PhotoGallery();
    this.lastSelected = 0;
    this.selected = ko.observable();
    self.activeTab.subscribe(function(val){self.card.activeTab = val;});
    self.card.tiles.subscribe(function(val){
        if (val.length === 0) {
            self.activeTab(null);
        }
    });

    var getfileListNode = function(){
        var fileListNodeId;
        var fileListNodes = params.card.model.nodes().filter(
            function(val){
                if (val.datatype() === 'file-list' && self.card.nodegroupid == val.nodeGroupId())
                    return val;
            });
        if (fileListNodes.length) {
            fileListNodeId = fileListNodes[0].nodeid;
        }
        return fileListNodeId;
    };

    this.fileListNodeId = getfileListNode();

    this.maxFilesize = ko.computed(function(){
        var mfs = "Missing maxFilesize";
        self.card.widgets().forEach(function(widget){
            if (widget.node_id() === self.fileListNodeId) {
                mfs = widget.config.maxFilesize() || "--";
            }
        });
        return mfs;
    });

    this.acceptedFiles = ko.computed(function(){
        return self.card.widgets().find(widget=>widget.node_id() === self.fileListNodeId)?.config.acceptedFiles() || arches.translations.allFormatsAccepted;
    });

    this.cleanUrl = function(url) {
        const httpRegex = /^https?:\/\//;
        return !url || httpRegex.test(url) || url.startsWith(arches.urls.url_subpath) ? url :
            (arches.urls.url_subpath + url).replace('//', '/');
    };

    this.iiifUrl = function(name, size) {
        if (size !== 'max') size = size + ','
        return arches.urls.url_subpath + '/iiifserver/iiif/2/' + name + '/full/' + size + '/0/default.jpg';
    }

    this.getUrl = function(tile, size){
        var url = '';
        var name = '';
        var fileId = null;
        var val = ko.unwrap(tile.data[this.fileListNodeId]);
        if (val && val.length == 1) {
            {
                url = self.cleanUrl(ko.unwrap(val[0].url)) || ko.unwrap(val[0].content);
                name = ko.unwrap(val[0].name);
                fileId = ko.unwrap(val[0].file_id) || null;
                // Cantaloupe serves the sanitised stored filename, not the uploaded display name.
                var path = ko.unwrap(val[0].path);
                var storedName = path ? path.split('/').pop() : name;
                if (url && storedName){
                    url = self.iiifUrl(storedName, size || 'max');
                }
            }
        }
        return {url: url, name: name, fileId: fileId};
    };

    // One draft name and error per file id, so reading them never touches a tile.
    const renameInputs = {};
    this.renameInput = function(tile) {
        var info = self.getUrl(tile);
        if (!renameInputs[info.fileId]) {
            var path = ko.unwrap(ko.unwrap(tile.data[self.fileListNodeId])[0].path) || info.name;
            renameInputs[info.fileId] = {
                name: ko.observable(path.split('/').pop()),
                error: ko.observable('')
            };
        }
        return renameInputs[info.fileId];
    };

    // Resolves true when there is nothing to rename or the rename succeeded, false when it failed.
    this.renameFile = function(tile) {
        var fileId = self.getUrl(tile).fileId;
        var input = self.renameInput(tile);
        var entry = ko.unwrap(tile.data[self.fileListNodeId])[0];
        input.error('');
        var csrf = document.cookie.split('; ').find(function(c) { return c.startsWith('csrftoken='); });
        return fetch(arches.urls.url_subpath + '/file-rename/' + fileId, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrf ? csrf.split('=')[1] : ''
            },
            body: JSON.stringify({name: input.name()})
        }).then(function(response) {
            return response.json().then(function(data) {
                if (!response.ok) {
                    input.error(data.message || response.statusText);
                    return false;
                }
                // A later card Save sends the whole tile, so it must hold the new path.
                var renamed = Object.assign({}, entry);
                [['file_id', data.file_id], ['url', data.url], ['path', data.path], ['name', data.name]].forEach(function(pair) {
                    if (ko.isObservable(entry[pair[0]])) {
                        renamed[pair[0]] = ko.observable(pair[1]);
                    } else {
                        renamed[pair[0]] = pair[1];
                    }
                });
                tile.data[self.fileListNodeId]([renamed]);
                input.name(data.name);
                return true;
            });
        }).catch(function(e) {
            input.error(String(e));
            return false;
        });
    };

    const HIDDEN_WIDGET_ALIASES = ['copyright_holder', 'copyright_type'];

    this.isHiddenWidget = function(widget) {
        var node = self.form.nodeLookup[widget.node_id()];
        return HIDDEN_WIDGET_ALIASES.includes(ko.unwrap(node.alias));
    };

    // Metadata is held per file id, never on tile observables, so reading it cannot dirty a tile.
    const metadataByFile = ko.observable({});
    const metadataRequested = new Set();

    this.imageMetadataFields = function(tile) {
        var fileId = self.getUrl(tile).fileId;
        return metadataByFile()[fileId] || null;
    };

    this.loadImageMetadata = function(tile, event) {
        var fileId = self.getUrl(tile).fileId;
        if (!event.target.open || !fileId || metadataRequested.has(fileId)) return;
        metadataRequested.add(fileId);
        imageMetadata.fetchImageMetadata(fileId).then(function(data) {
            metadataByFile(Object.assign({}, metadataByFile(), {[fileId]: data.fields}));
        });
    };

    this.uniqueId = uuid.generate();
    this.uniqueidClass = ko.computed(function() {
        return "unique_id_" + self.uniqueId;
    });

    this.showThumbnails = ko.observable(false);

    this.selectDefault = function(){
        var self = this;
        return function() {
            var selectedIndex = self.card.tiles.indexOf(self.selected());
            if(self.card.tiles().length > 0 && selectedIndex === -1) {
                selectedIndex = 0;
            }
            self.card.tiles()[selectedIndex];
            self.photoGallery.selectItem(self.card.tiles()[selectedIndex]);
        };
    };
    this.defaultSelector = this.selectDefault();

    this.displayContent = ko.pureComputed(function(){
        var photo;
        var selected = this.card.tiles().find(
            function(tile){
                return tile.selected() === true;
            });
        if (selected) {
            this.selected(selected);
            this.tile = selected;
            photo = this.getUrl(selected).url;
        }
        else {
            this.selected(undefined);
        }
        return photo;
    }, this);

    if (this.displayContent() === undefined) {
        var selectedIndex = 0;
        if (
            this.card.tiles().length > 0 &&
            this.form &&
            (ko.unwrap(this.form.selection) && this.form.selection() !== 'root') ||
            (this.form && !ko.unwrap(this.form.selection))) {
            this.photoGallery.selectItem(this.card.tiles()[selectedIndex]);
        }
    }

    this.removeTile = function(val){
        //TODO: Upon deletion select the tile to the left of the deleted tile
        //If the deleted tile is the first tile, then select the tile to the right
        // var tileCount = this.parent.tiles().length;
        // var index = this.parent.tiles.indexOf(val);
        val.deleteTile();
        setTimeout(self.defaultSelector, 150);
    };

    this.selectingFromBar = false;
    this.selectFromBar = function(tile) {
        self.selectingFromBar = true;
        self.photoGallery.selectItem(tile);
        self.selectingFromBar = false;
    };

    this.selectingFromList = false;
    this.selectFromList = function(tile) {
        self.selectingFromList = true;
        self.photoGallery.selectItem(tile);
        self.selectingFromList = false;
    };

    this.moveTile = function(tile, position) {
        var tiles = self.card.tiles().slice();
        var from = tiles.indexOf(tile);
        var to = Math.min(Math.max(parseInt(position, 10) - 1, 0), tiles.length - 1);
        if (from === -1 || isNaN(to) || from === to) {
            return;
        }
        if (!self.savedOrder()) {
            self.savedOrder(tiles.slice());
        }
        tiles.splice(from, 1);
        tiles.splice(to, 0, tile);
        self.card.tiles(tiles);
    };

    this.moveUp = function(tile) {
        self.moveTile(tile, self.card.tiles.indexOf(tile));
    };

    this.moveDown = function(tile) {
        self.moveTile(tile, self.card.tiles.indexOf(tile) + 2);
    };

    this.moveFirst = function(tile) {
        self.moveTile(tile, 1);
    };

    this.moveLast = function(tile) {
        self.moveTile(tile, self.card.tiles().length);
    };

    this.positionChange = function(tile, e) {
        self.moveTile(tile, e.target.value);
    };

    this.positionKeydown = function(tile, e) {
        if (e.key === 'Enter') {
            e.target.blur();
        } else if (e.key === 'ArrowUp') {
            self.moveUp(tile);
            return false;
        } else if (e.key === 'ArrowDown') {
            self.moveDown(tile);
            return false;
        }
        return true;
    };

    this.savedOrder = ko.observable(null);

    this.positionChanged = function(tile) {
        var saved = self.savedOrder();
        return !!saved && saved.indexOf(tile) !== self.card.tiles.indexOf(tile);
    };

    this.orderChanged = ko.pureComputed(function() {
        return self.card.tiles().some(self.positionChanged);
    });

    // Tree drag-and-drop also lands here and saves the whole current order, pending moves included.
    // Core only updates tile.sortorder once the request completes, and every tile save posts its
    // sortorder, so a save sent in between would write the old position back.
    var reorderTiles = self.card.reorderTiles;
    self.card.reorderTiles = function() {
        self.card.tiles().forEach(function(tile, index) {
            tile.sortorder = index;
        });
        self.savedOrder(null);
        return reorderTiles.apply(this, arguments);
    };

    this.saveOrder = function() {
        if (self.orderChanged()) {
            self.card.reorderTiles();
        }
        self.savedOrder(null);
    };

    this.resetOrder = function() {
        var saved = self.savedOrder();
        if (!saved) {
            return;
        }
        // tiles uploaded or deleted since the first move keep the current list's membership
        var rank = function(tile) {
            var i = saved.indexOf(tile);
            return i === -1 ? saved.length : i;
        };
        self.card.tiles(self.card.tiles().slice().sort(function(a, b) { return rank(a) - rank(b); }));
        self.savedOrder(null);
    };

    this.storedBasename = function(tile) {
        var path = ko.unwrap(ko.unwrap(tile.data[self.fileListNodeId])[0].path) || self.getUrl(tile).name;
        return path.split('/').pop();
    };

    this.nameChanged = function(tile) {
        if (!self.card.isWritable || !self.getUrl(tile).fileId) {
            return false;
        }
        return self.renameInput(tile).name() !== self.storedBasename(tile);
    };

    // order first, so the tile save below already carries the new sortorder
    this.saveTileAndOrder = function(tile) {
        if (self.loading()) {
            return;
        }
        self.saveOrder();
        var save = function() {
            if (tile.dirty()) {
                tile.save();
            }
        };
        if (!self.nameChanged(tile)) {
            return save();
        }
        // loading stays on until tile.save() clears it, so Save is disabled for the whole sequence
        self.loading(true);
        // a failed rename shows its message and stops the save
        return self.renameFile(tile).then(function(ok) {
            if (ok && tile.dirty()) {
                save();
            } else {
                self.loading(false);
            }
        });
    };

    this.resetTileAndOrder = function(tile) {
        tile.reset();
        self.resetOrder();
        if (self.getUrl(tile).fileId) {
            var input = self.renameInput(tile);
            input.name(self.storedBasename(tile));
            input.error('');
        }
    };

    if (this.form && ko.unwrap(this.form.resourceId)) {
        this.card.resourceinstanceid = ko.unwrap(this.form.resourceId);
    } else if (this.card.resourceinstanceid === undefined && this.card.tiles().length === 0) {
        this.card.resourceinstanceid = uuid.generate();
    }

    function sleep(milliseconds) {
        var start = new Date().getTime();
        for (var i = 0; i < 1e7; i++) {
            if ((new Date().getTime() - start) > milliseconds){
                break;
            }
        }
    }

    this.addTile = function(file){
        var acceptedFileFormats;
        var loadFile;
        acceptedFileFormats = ((ko.unwrap(self.acceptedFiles)).split(',').map(item=>item.trim())).map(format => format.replace('.', ''));
        if(ko.unwrap(self.acceptedFiles) != arches.translations.allFormatsAccepted && acceptedFileFormats !== undefined && acceptedFileFormats.length > 0){
            var fileType = file.name.split('.').pop().toLowerCase();
            if(acceptedFileFormats.includes(fileType)){
                loadFile = true;
            }
            else{
                loadFile = false;
            }
        }
        else{
            loadFile = true;
        }

        if (loadFile === true) {
            var newtile;
            newtile = self.card.getNewTile();
            var emptyStr = function() {
                return {[arches.activeLanguage]: {
                    direction: arches.languages.find(lang => lang.code == arches.activeLanguage).default_direction,
                    value: '',
                }};
            };
            var tilevalue = {
                name: file.name,
                accepted: true,
                height: file.height,
                lastModified: file.lastModified,
                size: file.size,
                status: file.status,
                type: file.type,
                width: file.width,
                url: null,
                file_id: null,
                index: 0,
                content: window.URL.createObjectURL(file),
                error: file.error,
                altText: emptyStr(),
                title: emptyStr(),
                attribution: emptyStr(),
                description: emptyStr()
            };
            newtile.data[self.fileListNodeId]([tilevalue]);
            newtile.formData.append('file-list_' + self.fileListNodeId, file, file.name);
            newtile.resourceinstance_id = self.card.resourceinstanceid;
            if (self.card.tiles().length === 0) {
                sleep(50);
            }
            newtile.save();
            self.card.newTile = undefined;
        }
        else{
            params.pageVm.alert(new AlertViewModel(
                'ep-alert-red',
                arches.translations.incorrectFileFormat,
                arches.translations.fileFormatNotAccepted(ko.unwrap(self.acceptedFiles)),
                null,
                function(){}
            ));
        }
    };

    this.dropzoneOptions = {
        url: "arches.urls.root",
        dictDefaultMessage: '',
        autoProcessQueue: false,
        uploadMultiple: true,
        autoQueue: false,
        clickable: ".fileinput-button." + this.uniqueidClass(),
        previewsContainer: '#hidden-dz-previews',
        init: function() {
            self.dropzone = this;
            this.on("addedfile", self.addTile, self);
            this.on("error", function(file, error) {
                file.error = error;
            });
        }
    };
};

export default ko.components.register('photo-gallery-card', {
    viewModel: viewModel,
    template: photoGalleryCardTemplate,
});
