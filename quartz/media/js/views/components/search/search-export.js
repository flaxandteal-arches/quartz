// Override of the Arches search export panel that adds an XML format.
// Differences from upstream:
//  - the format is only reset to CSV when the resource type filter is cleared
//    if the selected format actually needs that filter (tile excel, geojson),
//    so XML (which works across all resource types) is kept.
//  - an immediate XML export is fetched in the panel rather than opened in a
//    new tab, so "nothing to export" and search errors are shown in the panel
//    (not as raw JSON) and a successful download says how many places were
//    exported and why the rest were skipped (X-Export-Summary header).

import $ from 'jquery';
import ko from 'knockout';
import arches from 'arches';
import searchExportTemplate from 'templates/views/components/search/search-export.htm';
import 'bindings/fadeVisible';
import 'bindings/clipboard';
import 'views/components/simple-switch';


const componentName = 'search-export';
const viewModel = function(sharedStateObject) {
    var self = this;

        
    this.total = sharedStateObject.total;
    this.query = sharedStateObject.query;
    this.selectedPopup = sharedStateObject.selectedPopup;
    this.downloadStarted = ko.observable(false);
    this.reportlink = ko.observable(false);
    this.format = ko.observable('tilecsv');
    this.precision = ko.observable(6);
    this.result = ko.observable();
    this.emailInput = ko.observable(arches.userEmail);
    this.userName = ko.observable(arches.userName);
    this.exportName = ko.observable();
    this.celeryRunning = ko.observable(arches.celeryRunning);
    this.hasExportHtmlTemplates = ko.observable(arches.exportHtmlTemplates.length > 0);
    this.downloadPending = ko.observable(false);
    this.hasResourceTypeFilter = ko.observable(!!sharedStateObject.query()['resource-type-filter']);
    this.exportSystemValues = ko.observable(false);
    this.copyGeojsonText = ko.observable("");
    this.showCopyText = ko.observable(false);

    this.query.subscribe(function(val) {
        if (val['resource-type-filter']) {
            self.hasResourceTypeFilter(true);
        }
        else {
            self.hasResourceTypeFilter(false);
        }
    });

    this.hasResourceTypeFilter.subscribe(function(val) {
        if (!val && ['tilexl', 'geojson'].includes(self.format())) {
            self.format('tilecsv');
        }
    });

    this.url = ko.computed(function() {
        var url = arches.urls.export_results;
        var urlparams = ko.unwrap(self.query);
        urlparams.format = self.format();
        urlparams.reportlink = self.reportlink();
        urlparams.precision = self.precision();
        urlparams.total = self.total();
        urlparams.exportsystemvalues = self.exportSystemValues();
        url = url + '?' + $.param(urlparams);
        return url;
    });

    this.geojsonUrl = ko.pureComputed(function(){
        if (ko.unwrap(self.format()) === 'geojson') {
            var exportPath = self.url().replace('search/export_results', 'api/search/export_results');
            return window.location.origin + exportPath;
        } else {
            return null;
        }
    });

    this.copyGeojsonUrlText = function(){
        self.copyGeojsonText("Geojson url copied to clipboard.")
        self.showCopyText(true);
        window.setTimeout(function(){
            self.showCopyText(false);
        }, 6000);
    };

    this.getExportData = function(){
        var payload = ko.unwrap(this.query);
        self.downloadPending(true);
        payload.format = this.format();
        payload.reportlink = this.reportlink();
        payload.precision = this.precision();
        payload.total = this.total();
        payload.email = this.emailInput();
        payload.exportName = this.exportName() || "Arches Export";
        payload.exportsystemvalues = this.exportSystemValues();
        $.ajax({
            type: "GET",
            url: arches.urls.export_results,
            data: payload
        }).done(function(response) {
            self.downloadPending(false);
            self.downloadStarted(true);
            window.setTimeout(function(){
                self.downloadStarted(false);
            }, 9000);
            self.result(response.message);
        });
    };

    this.downloadXml = function(){
        self.downloadPending(true);
        var showMessage = function(message) {
            self.downloadPending(false);
            self.result(message);
            self.downloadStarted(true);
            window.setTimeout(function(){
                self.downloadStarted(false);
            }, 20000);
        };
        fetch(this.url(), {credentials: 'same-origin'}).then(function(response) {
            var type = response.headers.get('Content-Type') || '';
            if (type.indexOf('application/json') !== -1) {
                return response.json().then(function(body) {
                    showMessage(body.message || 'Export failed');
                });
            }
            if (!response.ok) {
                showMessage('Export failed');
                return null;
            }
            var summary = decodeURIComponent(response.headers.get('X-Export-Summary') || '');
            var disposition = response.headers.get('Content-Disposition') || '';
            var match = /filename="([^"]+)"/.exec(disposition);
            return response.blob().then(function(blob) {
                var link = document.createElement('a');
                link.href = window.URL.createObjectURL(blob);
                link.download = match ? match[1] : 'heritage-register.xml';
                document.body.appendChild(link);
                link.click();
                document.body.removeChild(link);
                window.URL.revokeObjectURL(link.href);
                showMessage(summary);
            });
        }).catch(function() {
            showMessage('Export failed');
        });
    };

    this.executeExport = function(limit){
        if (ko.unwrap(self.format()) === 'geojson' && this.total() <= limit) {
            window.open(this.geojsonUrl());
        } else if (this.total() > limit) {
            this.getExportData();
        } else if (ko.unwrap(self.format()) === 'xml' && this.total() > 0) {
            this.downloadXml();
        } else if (this.total() > 0) {
            window.open(this.url());
        }
    };

    sharedStateObject.searchFilterVms[componentName](this);
};

export default ko.components.register(componentName, {
    viewModel: viewModel,
    template: searchExportTemplate,
});
