import ko from 'knockout';
import arches from 'arches';
import BaseFilter from 'views/components/search/base-filter';
import customFiltersTemplate from 'templates/views/components/search/custom-filters.htm';

var componentName = 'custom-filters';
const viewModel = BaseFilter.extend({
    initialize: async function(options) {
        options.name = 'Custom Filters';

        this.requiredFilters = ['term-filter'];
        BaseFilter.prototype.initialize.call(this, options);

        this.config = {rules: [], defaults: {}};
        this.rules = ko.observableArray();
        this.activeRules = ko.observableArray();
        try {
            const response = await fetch(arches.urls.api_search_component_data + componentName);
            if (response.ok) {
                const data = await response.json() || {};
                this.config = {rules: data.rules || [], defaults: data.defaults || {}};
            } else {
                console.error('Custom filters: view_data returned ' + response.status);
            }
        } catch (error) {
            console.error('Custom filters: view_data fetch failed', error);
        }
        this.rules(this.config.rules);

        // Defaults go into the query before registering: other filters restore from it once
        // every filter has registered, and anything written later never gets its pill drawn.
        var queryObj = this.query();
        Object.keys(this.config.defaults).forEach(function(key) {
            if (!(key in queryObj)) {
                queryObj[key] = JSON.stringify(this.config.defaults[key]);
            }
        }, this);
        this.query(queryObj);

        this.searchFilterVms[componentName](this);

        if (this.searchViewFiltersLoaded() === false) {
            this.searchViewFiltersLoaded.subscribe(function() {
                this.restoreState();
            }, this);
        } else {
            this.restoreState();
        }
    },

    updateQuery: function() {
        var queryObj = this.query();
        if (this.activeRules().length > 0) {
            queryObj[componentName] = JSON.stringify(this.activeRules());
        } else {
            delete queryObj[componentName];
        }
        this.query(queryObj);
    },

    activateRule: function(rule) {
        if (this.activeRules().includes(rule.id)) {
            return;
        }
        this.activeRules.push(rule.id);
        this.getFilter('term-filter').addTag(rule.label, this.name, ko.observable(false));
        this.updateQuery();
    },

    clearRules: function() {
        this.config.rules.forEach(function(rule) {
            if (this.activeRules().includes(rule.id)) {
                this.getFilter('term-filter').removeTag(rule.label);
            }
        }, this);
        this.activeRules([]);
        this.updateQuery();
    },

    restoreState: function() {
        this.activeRules([]);
        var ruleIds = JSON.parse(this.query()[componentName] || '[]');
        this.config.rules.forEach(function(rule) {
            if (ruleIds.includes(rule.id)) {
                this.activeRules.push(rule.id);
                this.getFilter('term-filter').addTag(rule.label, this.name, ko.observable(false));
            }
        }, this);
    },

    // The term filter calls this on every pill removal, whichever pill it was.
    clear: function() {
        var labels = this.getFilter('term-filter').filter.tags()
            .filter(function(tag) { return tag.type === this.name; }, this)
            .map(function(tag) { return tag.text; });
        this.activeRules(this.config.rules
            .filter(function(rule) { return labels.includes(rule.label); })
            .map(function(rule) { return rule.id; }));
        this.updateQuery();
    }
});

export default ko.components.register(componentName, {
    viewModel: viewModel,
    template: customFiltersTemplate,
});
