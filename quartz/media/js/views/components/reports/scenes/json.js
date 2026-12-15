import ko from "knockout";
import reportUtils from "utils/report";
import arches from "arches";
import JsonTemplate from "templates/views/components/reports/scenes/json.htm";
import "viewmodels/widget";
import "bindings/codemirror";
import "bindings/reports";

// Overrides arches_her's scene: its generateArchesURL("resources") throws because ARCHES_URLS has no such key here.
export default ko.components.register("views/components/reports/scenes/json", {
    viewModel: function (params) {
        var self = this;

        Object.assign(self, reportUtils);
        self.selectedJSON = ko.observable();
        self.selectedFormat = ko.observable();
        self.codeMirrorJsonLDMode = ko.observable();
        self.codeMirrorJsonMode = ko.observable();
        self.resourceInstanceId = params.resourceInstanceId;
        self.json = {};
        self.visible = {
            json: ko.observable(true),
        };

        const load = async (format) => {
            try {
                const response = await fetch(
                    `${arches.urls.api_resources(self.resourceInstanceId)}?format=${format}`
                );
                if (!response.ok) {
                    return `${format} is not available for this resource (error ${response.status}).`;
                }
                return JSON.stringify(await response.json(), null, 2);
            } catch (e) {
                return `${format} could not be loaded: ${e.message}`;
            }
        };

        self.setSelectedJson = async (format) => {
            if (!self.json[format]) {
                self.json[format] = await load(format);
            }
            self.selectedJSON(self.json[format]);
            self.selectedFormat(format);
            self.codeMirrorJsonLDMode(format == "json-ld");
            self.codeMirrorJsonMode(format != "json-ld");
        };
        self.setSelectedJson("json");
    },
    template: JsonTemplate,
});
